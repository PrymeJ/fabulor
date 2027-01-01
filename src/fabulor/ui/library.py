# THEME_ANIM_TODO: LibraryPanel, BookDelegate
import functools
import logging
import random
import re
import time
import unicodedata
from collections import namedtuple
from PySide6.QtWidgets import (
    QVBoxLayout, QFrame, QPushButton, QHBoxLayout, QComboBox, QLineEdit, QStyledItemDelegate, QListView, QStyleOptionViewItem, QStyle, QStyleOptionComboBox,
    QStylePainter, QApplication,
)
from PySide6.QtCore import QThreadPool, QEvent, QAbstractListModel, QModelIndex, QSize, QTimer, Property, QPropertyAnimation, QVariantAnimation
from PySide6.QtCore import Qt, Signal, QRect, QPoint
from typing import Optional
from ..models.book import Book
from .icon_utils import render_logo_placeholder, render_logo_placeholder_bordered
from .line_edit_dragfix import DragSafeLineEdit
from . import scrollbar_jump
from .cover_memory import COVERS
from PySide6.QtGui import QPixmap, QImage, QColor, QFont, QFontMetrics, QPolygon, QPainter, QValidator, QCursor
from PIL import Image, ImageFilter

logger = logging.getLogger(__name__)

# View mode: (internal_key, [display_name_options])
ONE_PER_ROW_MODE   = ("1 per row", ["1 Flew Over", "1 Tree", "Ready Player 1", "1, None", "Power of 1", "1st Circle", "1st Law"])
TWO_PER_ROW_MODE   = ("2 per row", ["2 Cities", "2 Towers", "Swim-2-Birds", "2nd Sex", "2nd Sons"])
THREE_PER_ROW_MODE = ("3 per row", ["3 Body", "3 Stigmata", "3 Kingdoms", "Drawing of the 3", "3 Lives", "The 3rd Man", "3rd Policeman", "3 Guineas", "3 Comrades"])
SQUARE_MODE        = ("Square",    ["Washington Sq."])
LIST_MODE          = ("List",      ["Cannery Row", "Tamarisk Row"])
VIEW_MODES = [ONE_PER_ROW_MODE, TWO_PER_ROW_MODE, THREE_PER_ROW_MODE, SQUARE_MODE, LIST_MODE]

# Full title/author geometry for one List-mode row, computed once by
# BookDelegate._list_author_layout and consumed by BOTH the paint path and the click/cursor
# hit-test so they can never disagree about where the author block is. `author_active_rect` /
# `author_active_disp` are the rect + string the author is ACTUALLY drawn with this paint
# (resting = author_rect/disp_author; invaded = full_rect/author).
_ListLayout = namedtuple("_ListLayout", [
    "title", "author", "fm_title", "fm_author",
    "disp_title", "disp_author", "title_rect", "author_rect", "full_rect",
    "expand_title", "expand_author", "time_rect", "time_w",
    "author_active_rect", "author_active_disp",
])


def _initial_list_expand_field(title_elided):
    """Which field (if any) starts expanded the moment a row BECOMES the keyboard selection —
    before any Left/Right has been pressed on it. A long title expands immediately (whether or
    not the author is also long is irrelevant to this decision — see _next_list_expand_field's
    docstring for how author length affects what Right does FROM here); a long author never
    starts pre-expanded — it only expands on an explicit Right press. Short/short never
    expands. See _next_list_expand_field for the two/one-state transition table this feeds
    into."""
    return "title" if title_elided else None


def _next_list_expand_field(key, current_field, title_elided, author_elided):
    """Pure state-transition table for List-mode keyboard title/author expand
    (LibraryPanel._apply_list_expand_shortcut). `current_field` is the row's CURRENT forced
    field (from _initial_list_expand_field, or a prior press — "title"/"author"/None); returns
    the NEXT field (same shape). No Qt/paint dependency — the caller derives
    title_elided/author_elided from _list_author_layout's own output (disp_title != title,
    etc.), so this never re-measures text itself.

    This is a 1- or 2-state machine per row, NOT a 3-state default/title/author cycle — which
    states are reachable depends on which fields are actually long:
      - both short            -> only None is reachable; Left/Right always no-op.
      - long title, short author -> {"title", None}; starts at "title" (see
        _initial_list_expand_field). Right: title -> None. Left: None -> title.
      - short title, long author -> {None, "author"}; starts at None. Right: None -> author.
        Left: author -> None.
      - both long              -> {"title", "author"}; starts at "title". Right/Left TOGGLE
        directly between the two — None is never reachable once both fields are long, since
        collapsing title would just re-reveal an author that's ALSO going to expand.
    A field that isn't actually truncated can never become the next state (short-field guard)
    — the caller compares the return value against current_field to detect a no-op, so
    returning current_field unchanged IS the no-op signal for both "already there" and "short
    field, can't expand"."""
    if key == Qt.Key.Key_Right:
        if current_field == "author":
            return current_field  # already there
        if current_field == "title":
            return "author" if author_elided else None  # both long -> author; else -> default
        return "author" if author_elided else current_field  # None -> author, or no-op
    else:  # Key_Left
        if current_field == "title":
            return current_field
        if current_field == "author":
            return "title" if title_elided else None  # both long -> title; else -> default
        return "title" if title_elided else current_field

# Constants for Virtual Scrolling
ITEM_DIMENSIONS = {
    # w=95 (was 96), copied from Square (2026-07-10) so the two modes' covers/gaps align
    # pixel-for-pixel when toggling between them (`3`/`4` keys) — before this, 3-per-row's
    # cover was 1px wider than Square's, so columns visibly shifted right on toggle. h left
    # at 146, and _GRID_MARGINS' "3 per row" left at (4, 2, 0, 2) (NOT copied to Square's
    # (4, 0, 0, 4)) — deliberately: matching Square's top=0/bottom=4 shape here shifts the
    # grid's starting row down and reproduces a ~50px top gap (tried twice — an all-in-top-
    # margin remainder fix matching Square, and a top/bottom split — both reverted, same gap
    # either way). Confirmed live (2026-07-10) that width alone is enough for `3`/`4` toggle
    # alignment; the remaining top=2/bottom=2 vs Square's top=0/bottom=4 asymmetry is a known,
    # deliberately unresolved follow-up — see TODO.md.
    "3 per row": {"w": 95,  "h": 146, "cols": 3},
    # 95x95 — h=95 is the known-working row-fit value (5 rows in the 477px viewport). w=95:
    # with left=4/right=0 (_GRID_MARGINS), each cell lays out as [4px margin][91px cover] =
    # 95px, giving a true 91x91 square cover. The freed width from 3 cells (96->95 each) lands
    # entirely in the window's own trailing gutter (right of the last column, before the
    # scrollbar) — nothing else needs to change to absorb it, and the 4px gap between adjacent
    # covers (left=4 + previous cell's right=0) is untouched. Do NOT trust arithmetic alone for
    # a cell-size change here — a prior 94x94 attempt (shrinking both dims together) passed on
    # paper but was visually wrong live (10px gaps, a 7px sliver); verify any change against the
    # real running app. See NOTES.md.
    "Square":    {"w": 95,  "h": 95,  "cols": 3},
    # 145x234. h=234: viewport-top-of-first-cover to window-bottom was measured live at 469px
    # (with the OLD top=8 layout — 477-8=469). 2 rows * 234 = 468, 1px short of 469 (235 would
    # overshoot). The top/bottom margin was then swapped (top=0, bottom=8 — see the
    # _GRID_MARGINS "2 per row" comment) so the true first row sits flush with the viewport
    # top and the true last row gets a real trailing margin instead of none — same fix shape
    # as Square's boundary-margin swap. w=145 (NOT the naive 146 = 2*118 cover + 20+8 margins
    # summing to exactly 292, the nominal viewport width): confirmed live that an EXACT match
    # to 292 collapsed the grid to a single column — QListView's default frameWidth is 1px,
    # consumed from both sides (2px total), so the real usable width is 290, and 146 gave Qt
    # zero slack to work with. 145 (2*145=290) is the tight-fit boundary. The 1px lost from the
    # original 146 plan came out of the outer margins (20->19 each), NOT the middle gap, which
    # stays exactly 16px as originally chosen — see _GRID_MARGINS' column-aware note.
    # h=237 (was 234, 2026-07-10). Cover grown 118x180->128x195 (same AR: 128/195~=0.656 vs
    # 118/180~=0.656). This value solves the FULL layout as one system rather than one variable
    # at a time (an earlier one-lever-at-a-time approach — 229, then 230 — kept producing
    # results that didn't converge on what was actually wanted): with gaps cover->title=+2,
    # title->author=+0 (both already tuned live) and measured title_h+author_h~=34px, cell_h=237
    # gives exactly 2*237+3=477 — a full 2 rows PLUS a 3px top gutter (matching Square's
    # near-flush ~2-3px top gap, see _apply_view_mode), with NO leftover for a 3rd-row sliver,
    # AND a 6px trailing gap after the author line (real breathing room, well short of the 13px
    # that felt "too much" but nowhere near the ~0px that let a title collide with the next
    # row's cover in an earlier now-abandoned 130x198 attempt).
    "2 per row": {"w": 145, "h": 237, "cols": 2},
    "1 per row": {"w": 292, "h": 159, "cols": 1},
    "List":      {"w": 290, "h": 28,  "cols": 1}
}

SORT_KEY_MAP = {
    "Title":       "title",
    "Author":      "author",
    "Last Played": "last_played",
    "Last Added":  "date_added",
    "Progress":    "progress",
    "Duration":    "duration",
    "Year":        "year",
    "Finished":    "finished",
}

MIN_PROGRESS = 1.0  # seconds: the playing book's live position below this is treated as zero.
                    # Whether a book has a progress is Book.shows_progress, not this.

PRELOAD_INTERVAL_MS = 50   # ms between preload timer ticks
PRELOAD_BATCH_SIZE  = 4    # covers dispatched per tick (~80/s). Chosen by measuring the real
                           # warm path's MAIN-thread jank (heartbeat, warming in isolation after
                           # startup settle) at 50ms interval: batch 3 = 5 blocks>18ms / 25ms max,
                           # batch 4 = 6 blocks / 28ms max (indistinguishable from 3), batch 5 = 13
                           # blocks / 47ms max (clearly worse). So 4 buys ~33% faster warming for
                           # no meaningful extra jank; 5 is the wall. The cost is on the MAIN thread,
                           # NOT the off-thread LANCZOS: each worker fires TWO QueuedConnection
                           # completion slots (cover_loaded + sized_cover_loaded, each doing
                           # QImage->QPixmap + a dict write) and _preload_tick also does a synchronous
                           # get_active_cover_path DB read per book. Do NOT remove batching (dumping
                           # all workers at once froze the main thread ~766ms) and do NOT raise past 4
                           # without re-measuring the real two-slot path (an isolated one-slot sweep
                           # under-measures it and will mislead you toward a higher number).

# {book_id (int): QPixmap}, shared by BookModel, the idle preloader, Stats and Tags. Over the memory
# limit a full picture may be gone while its shrunk copy is still there: to draw a cover, ask
# COVERS.for_library or COVERS.any_size, not this.
_cover_cache = COVERS.full

# A year in a filter expression: optional leading minus (BCE — the DB stores negative years,
# see db.parse_year), then 1-4 digits. The 4-digit cap mirrors the Year field's own validator;
# _YearFilterValidator below enforces it at input time so a 5th digit can never be typed.
_YEAR_NUM = r'-?\d{1,4}'

def _parse_year_range(text: str):
    """Parse '>NNNN<NNNN' or '<NNNN>NNNN' into (min, max). Returns None if not a range.

    Accepts negative (BCE) years on either side: '>-500<-100' is a valid range.
    A degenerate range ('<1984>1984') is deliberately admitted — `lo <= hi`, not `lo < hi` —
    and yields exactly that year. '=1984' is the readable spelling of the same query.
    """
    import re
    m = re.fullmatch(rf'>({_YEAR_NUM})<({_YEAR_NUM})|<({_YEAR_NUM})>({_YEAR_NUM})', text)
    if not m:
        return None
    if m.group(1) is not None:
        lo, hi = int(m.group(1)), int(m.group(2))
    else:
        lo, hi = int(m.group(4)), int(m.group(3))
    return (lo, hi) if lo <= hi else None  # invalidate impossible ranges

def _is_year_number(text: str) -> bool:
    """True if `text` is a bare year: optional leading minus, 1-4 digits.

    Replaces the `str.isdigit()` test the bare `<`/`>` branches used to run. `isdigit()` is
    False for '-500', so every negative-year filter silently fell through to a text search —
    the same defect fixed in the Year *field* on 2026-07-30 (see db.parse_year), which had left
    the filter unable to express years the DB can store.
    """
    return re.fullmatch(_YEAR_NUM, text) is not None

def _parse_exact_year(text: str):
    """Parse '=NNNN' into an int year. Returns None if not an exact-year filter.

    Exists because a bare '1984' matches the YEAR 1984 *and* any title containing "1984" —
    the same collision '@' solves for authors. '<1984>1984' is the equivalent degenerate range
    and still works; this is the short spelling.
    """
    import re
    m = re.fullmatch(rf'=({_YEAR_NUM})', text)
    return int(m.group(1)) if m else None

def _is_incomplete_year_filter(text: str) -> bool:
    """True while the user is still typing a year filter — no red yet.

    Year filters never go red on no-match (all year branches set _filter_no_match = False), so
    this only governs the transient states. Deciding whether '<50' is complete or a half-typed
    '<500' is impossible from the input alone — any rule that consults the library would make
    the same keystroke behave differently per user — so incomplete states simply stay neutral.
    """
    import re
    # Operator alone, or with a partial number: <, >, =, <-, <2010, =-282
    if re.fullmatch(rf'[<>=]({_YEAR_NUM})?-?', text):
        return True
    # Range in progress: operator+number+DIFFERENT operator+incomplete number
    # >2010< or >2010<20 — but NOT >2010> (same operator = never valid)
    m = re.fullmatch(rf'([<>])({_YEAR_NUM})([<>])(-?\d*)', text)
    if m and m.group(1) != m.group(3):
        # Only incomplete if the second number isn't yet a full 4 digits (still being typed)
        return len(m.group(4).lstrip('-')) < 4
    return False


def _fold_char(c: str) -> str:
    """Fold a single character to its base Latin letter (š->s, ö->o, etc.) via NFKD
    decomposition + combining-mark removal. Returns `c` unchanged if it has no such
    decomposition (already-plain letters, digits, punctuation, non-Latin scripts)."""
    return "".join(ch for ch in unicodedata.normalize('NFKD', c) if not unicodedata.combining(ch)) or c


def _fold_diacritics(s: str) -> str:
    """Strip Latin-script diacritics from every character in `s` — no library, no
    hand-maintained substitution list. Used for SORTING only (see _sort_fold_key below);
    searching uses the asymmetric per-character matcher further down, not this bulk fold,
    because folding both sides of a search made an accented query match every plain
    occurrence of the base letter too (over-broad — live-reported 2026-09-10: typing Š or
    kė matched every plain s/ke in the library, not just the accented spelling). Does not
    help non-Latin scripts (Cyrillic, Greek, CJK) — out of scope, those aren't diacritic
    variants of Latin letters."""
    return "".join(c for c in unicodedata.normalize('NFKD', s) if not unicodedata.combining(c))


def _diacritic_char_matches(query_char: str, field_char: str) -> bool:
    """One character of the asymmetric diacritic-search rule: a PLAIN query character
    matches either that same plain field character OR its accented counterpart (typing
    's' finds both 's' and 'š'); an ACCENTED query character matches ONLY that exact
    accented field character, never the plain base letter (typing 'š' finds 'š' but not
    every plain 's' in the library) — common-typed-for-rare is intentional, rare-typed-
    for-common is not. Both sides are assumed already lowercased by the caller."""
    if query_char == field_char:
        return True
    folded_query = _fold_char(query_char)
    if folded_query != query_char:
        # query_char is itself accented (folding changed it) — no loosening, exact only.
        return False
    return folded_query == _fold_char(field_char)


_NO_SINGLE_FOLD = "\uffff"


@functools.lru_cache(maxsize=8192)
def _single_char_folds(field: str) -> str:
    """`field` with each character replaced by its fold when that fold is one character, else
    by a sentinel no plain query character equals. Same length as `field`."""
    out = []
    for c in field:
        f = _fold_char(c)
        out.append(f if len(f) == 1 else _NO_SINGLE_FOLD)
    return "".join(out)


@functools.lru_cache(maxsize=1024)
def _is_plain_query(query: str) -> bool:
    """True if every character of `query` is its own fold (no accent, no ligature)."""
    return _NO_SINGLE_FOLD not in query and all(_fold_char(c) == c for c in query)


def _diacritic_aware_find(query: str, field: str) -> bool:
    """True if `query` occurs as a substring of `field` under the asymmetric per-character
    rule in _diacritic_char_matches — checked at every possible alignment, same shape as a
    plain `in` substring test but character-rule-aware instead of exact-equality-only.
    Empty query matches anything (mirrors `"" in s == True`).

    Fast path for a query of plain characters (the usual case): a plain query character
    matches a field character exactly when the field character's fold is that one
    character, so the rule becomes a plain `in` on the cached folded field. It took 30-40 ms
    per Library update over 470 books with a persisted search, 2026-12-24."""
    if not query:
        return True
    if _is_plain_query(query):
        return query in _single_char_folds(field)
    qlen, flen = len(query), len(field)
    if qlen > flen:
        return False
    for start in range(flen - qlen + 1):
        if all(_diacritic_char_matches(query[i], field[start + i]) for i in range(qlen)):
            return True
    return False


def _diacritic_aware_startswith(query: str, field: str) -> bool:
    """Prefix-only variant of _diacritic_aware_find, for the '_title-prefix' operator."""
    if _is_plain_query(query):
        return _single_char_folds(field).startswith(query)
    if len(query) > len(field):
        return False
    return all(_diacritic_char_matches(query[i], field[i]) for i in range(len(query)))


class _YearFilterValidator(QValidator):
    """Caps year expressions in the search field at 4 digits per number.

    ONLY constrains strings already committed to being a year expression — i.e. starting with
    `<`, `>` or `=`. Everything else (tags, `_`, `@`, free text) is accepted untouched, because
    this one validator sits on a field that accepts every filter type.

    The grammar is pure — it never consults the library, so a keystroke behaves identically for
    every user (see _is_incomplete_year_filter for why library-aware validation was rejected):

        =  ->  optional '-', then up to 4 digits, then NOTHING (no range form)
        <  ->  optional '-', up to 4 digits, then optionally the OPPOSITE operator and a
        >      second number; a repeated operator ('>2000>') is never valid

    Rejecting rather than silently truncating is deliberate: the keystroke does nothing and the
    text stands, so the caret never jumps.
    """

    _EXACT = re.compile(rf'=(-?\d{{0,4}})?')
    _RANGE = re.compile(rf'([<>])(-?\d{{0,4}})(([<>])(-?\d{{0,4}}))?')

    def validate(self, text: str, pos: int):
        if not text or text[0] not in '<>=':
            return (QValidator.State.Acceptable, text, pos)

        if text[0] == '=':
            ok = self._EXACT.fullmatch(text) is not None
        else:
            m = self._RANGE.fullmatch(text)
            # A second operator must differ from the first: '>2000<' narrows, '>2000>' is
            # nonsense the parser could never resolve.
            ok = m is not None and (m.group(4) is None or m.group(4) != m.group(1))

        return (QValidator.State.Intermediate if ok else QValidator.State.Invalid, text, pos)

FONT_SIZES = {
    "1 per row": {
        "title":      (14, True),   # (px, bold)
        "author":     (14, False),
        "narrator":   (13, False),
        "year":       (14, False),
        "elapsed":    (14, False),
        "total":      (14, False),
        "percentage": (14, False),
    },
    "2 per row": {
        "title":      (13, True),
        "author":     (12, False),
        "elapsed":    (14, False),
        "total":      (14, False),
        "percentage": (14, False),
    },
    "3 per row": {
        "title":      (12, True),   # no-cover placeholder text band
        "author":     (12, False),
        "elapsed":    (12, False),
        "total":      (12, False),
        "percentage": (12, False),
    },
    "Square": {
        "title":      (12, True),   # no-cover placeholder text band
        "author":     (12, False),
        "elapsed":    (12, False),
        "total":      (12, False),
        "percentage": (12, False),
    },
    "List": {
        "title":      (14, True),
        "author":     (13, False),
        "total":      (13, False),
        "elapsed":    (13, False),
    },
}

ACTIVE_BOOK_STRIPE_WIDTH = 4 # for the List view
# Width reserved for the vertical scrollbar, so List-row layout (author + time column, both
# right-aligned) does NOT shift by the scrollbar's width when it appears/disappears as the
# filtered list grows/shrinks. See BookDelegate._row_content_width / _row_stable_right.
SCROLLBAR_EXTENT = 14

# Keyboard/mouse hover coexistence for the library list's Up/Down/PageUp/PageDown/Home/End
# navigation — same jitter-tolerant poll mechanism as StatsRowListView (stats_panel.py's
# _STATS_KBDNAV_HOVER_POLL_MS/_JITTER_PX), ported here 2026-09-18. See LibraryPanel's
# _enter_kbdnav_hover_mode docstring for why a poll (not the `entered` signal itself) is
# required: Qt's QAbstractItemView re-evaluates `entered` when content scrolls under a
# stationary cursor (exactly what a keyboard PageDown does via scrollTo), and there is no
# reliable way to tell that apart from genuine mouse movement from inside the signal handler.
_LIBRARY_KBDNAV_HOVER_POLL_MS = 60
_LIBRARY_KBDNAV_HOVER_JITTER_PX = 3


class _ComboItemDelegate(QStyledItemDelegate):
    """Paints hover/selected backgrounds for a QComboBox popup directly, bypassing native
    Qt/style item-view painting. On at least one confirmed real desktop (KDE/Plasma, Wayland,
    Fusion style), QComboBox QAbstractItemView::item:hover / ::item:selected QSS rules do not
    reach this popup's paint at all — verified by swapping the rule to a glaring, unmissable
    red and seeing zero visual change live, ruling out a color-choice/subtlety problem. Do not
    revert to QSS-only styling for this popup without re-confirming on the affected desktop.
    Reads panel._current_theme live at paint time (same theme dict BookDelegate uses), so it
    needs no separate theme-change plumbing — LibraryPanel.update_progress_bar_theme already
    keeps _current_theme fresh."""

    def __init__(self, panel: "LibraryPanel", parent=None):
        super().__init__(parent)
        self._panel = panel

    def paint(self, painter, option, index):
        theme = self._panel._current_theme or {}
        accent = theme.get('accent', '#ffffff')
        input_bg = theme.get('library_input_bg', theme.get('bg_dropdown', '#1e1e1e'))
        input_text = theme.get('library_input_text', theme.get('text', '#ffffff'))
        is_hot = bool(option.state & QStyle.State_MouseOver) or bool(option.state & QStyle.State_Selected)
        painter.save()
        painter.fillRect(option.rect, QColor(input_bg))
        if is_hot:
            painter.fillRect(option.rect, QColor(accent))
        painter.setPen(QColor(input_text) if not is_hot else QColor(input_bg))
        text = index.data(Qt.ItemDataRole.DisplayRole) or ""
        painter.drawText(option.rect.adjusted(4, 0, -4, 0), Qt.AlignVCenter | Qt.AlignLeft, text)
        painter.restore()

    def sizeHint(self, option, index):
        return QSize(option.rect.width(), 22)


class _ThemedComboBox(QComboBox):
    """Draws its own down-arrow instead of relying on the QComboBox::down-arrow QSS pseudo-
    element. On at least one confirmed real desktop (KDE/Plasma, Wayland, Fusion style),
    `image: none` + a border-triangle trick for ::down-arrow is ignored — the native style
    still paints its own arrow glyph, which renders as a plain light square/rectangle rather
    than a themed triangle (verified: reproduced in complete isolation, unrelated to the rest
    of the app). Same root cause and same fix shape as _ComboItemDelegate's popup-hover issue.
    Paints the base control (background/border/text) normally via the style — only the arrow
    sub-control rect is overridden — so the working parts of the native paint are untouched."""

    def __init__(self, panel: "LibraryPanel", parent=None, closed_labels=None):
        super().__init__(parent)
        self._panel = panel
        # Item data key → shorter text for the CLOSED box only; the popup keeps the full
        # label. sort_combo's "Last added" is too wide for its fixed 65px box, but the full
        # label is what tells the user `l` is its shortcut — so the popup keeps it.
        self._closed_labels = closed_labels or {}

    def paintEvent(self, event):
        # Same steps as QComboBox::paintEvent, with currentText swapped for the short label.
        style_painter = QStylePainter(self)
        style_painter.setPen(self.palette().color(self.foregroundRole()))
        base_opt = QStyleOptionComboBox()
        self.initStyleOption(base_opt)
        base_opt.currentText = self._closed_labels.get(self.currentData(), base_opt.currentText)
        style_painter.drawComplexControl(QStyle.ComplexControl.CC_ComboBox, base_opt)
        style_painter.drawControl(QStyle.ControlElement.CE_ComboBoxLabel, base_opt)
        style_painter.end()
        theme = self._panel._current_theme or {}
        accent = theme.get('accent', '#ffffff')
        input_bg = theme.get('library_input_bg', theme.get('bg_dropdown', '#1e1e1e'))
        # TEMPORARY (2026-08-04) — tracing a reported divergence between sort_combo's
        # and style_combo's arrow colors (both read the SAME self._panel._current_theme,
        # so a mismatch would mean their paintEvents ran at different times relative to
        # a _current_theme update, not that they read different data). Remove once
        # confirmed/fixed. See _resolve_theme_colors's matching probe below.
        logger.warning(
            f"[COMBO-ARROW-PAINT] combo={self.objectName() or id(self)!r} "
            f"accent={accent!r} t={time.perf_counter():.6f}"
        )
        opt = QStyleOptionComboBox()
        self.initStyleOption(opt)
        arrow_rect = self.style().subControlRect(
            QStyle.ComplexControl.CC_ComboBox, opt, QStyle.SubControl.SC_ComboBoxArrow, self)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        # Cover whatever the native style just painted in the arrow rect (same background the
        # rest of the box uses via QSS), then draw our own small downward triangle, matching
        # the size/margin the old QSS border-triangle used. arrow_rect spans the FULL control
        # height (including the rounded top/bottom-right corners) — filling it edge-to-edge
        # paints flat over those curved border pixels, squaring off the corners (regression
        # found live: corners went sharp once this landed). Inset the fill vertically so it
        # only covers the flat middle section, well clear of the border radius.
        corner_clearance = 6
        fill_rect = arrow_rect.adjusted(0, corner_clearance, 0, -corner_clearance)
        painter.fillRect(fill_rect, QColor(input_bg))
        cx = arrow_rect.center().x()
        top = arrow_rect.center().y() - 2
        triangle = QPolygon([
            QPoint(cx - 5, top),
            QPoint(cx + 5, top),
            QPoint(cx, top + 5),
        ])
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(accent))
        painter.drawPolygon(triangle)
        painter.end()


class LibraryPanel(QFrame):
    book_selected    = Signal(str)
    back_requested   = Signal()
    detail_requested = Signal(str)
    # (book_id, book_path): a cached cover was replaced in place (reload_covers_in_place).
    # Stats repaints from the shared _cover_cache.
    cover_reloaded   = Signal(int, str)

    _open_count = 0

    _SORT_DIRECTION_DEFAULTS = {
    "Title":       True,   # ascending, A→Z
    "Author":      True,   # ascending, A→Z
    "Year":        False,  # descending, newest→oldest
    "Duration":    False,  # descending, longest→shortest
    "Last Played": False,  # descending, most recent first
    "Last Added":  False,  # descending, newest first
    "Progress":    False,  # descending, highest first
    "Finished":    False,  # descending, most recently finished first
    }

    # Keyboard shortcuts handled by _list_key while the book LIST has focus (not the search
    # field — see _list_key). Values are sort_combo DATA keys (not display text): 'r' → "Last
    # Played" because the combo displays "Recent" but its data key is "Last Played". Progress /
    # Finished are conditional dropdown entries (only present when such books exist); the
    # handler no-ops silently when the field isn't in the combo (findData == -1).
    _SORT_KEY_SHORTCUTS = {
        Qt.Key.Key_P: "Progress",     Qt.Key.Key_T: "Title",
        Qt.Key.Key_A: "Author",       Qt.Key.Key_R: "Last Played",
        Qt.Key.Key_D: "Duration",     Qt.Key.Key_Y: "Year",
        Qt.Key.Key_F: "Finished",     Qt.Key.Key_L: "Last Added",
    }
    # Digit → style_combo index. VIEW_MODES order == dropdown population order, so digit N maps
    # directly to index N-1 (1→1-per-row, 2→2-per-row, 3→3-per-row, 4→Square, 5→List).
    _VIEW_MODE_SHORTCUTS = {
        Qt.Key.Key_1: 0, Qt.Key.Key_2: 1, Qt.Key.Key_3: 2,
        Qt.Key.Key_4: 3, Qt.Key.Key_5: 4,
    }
    # Every key _list_key actually handles (nav + activation + the two shortcut dicts above).
    # Single source of truth for MainWindow._handle_library_nothing_focused_key (app.py),
    # which forwards a key press to the list from Library's "nothing focused" Tab state (see
    # _handle_tab_escape) — it must recognize the SAME key set _list_key does, or a key that
    # works fine once the list already has focus silently does nothing from "nothing focused"
    # (confirmed live 2026-07-10: the forwarder only knew about arrow keys, so sort/view-mode
    # letters and digits — and Enter/Space/Alt+Enter — needed an explicit arrow-key press first
    # to "wake up" the list before they'd do anything).
    # PageUp/PageDown/Home/End (2026-07-10 fix, `52b7abb`) and Key_Period (middle-row jump)
    # were both added to _list_key after this set was first written and are included from the
    # start here — the earlier omission of PageUp/PageDown/Home/End from THIS set (they were
    # only added to _list_key itself) reproduced the exact "works once focused, silently does
    # nothing from 'nothing focused'" gap this set exists to prevent; caught and fixed in the
    # same pass that added Key_Period, before it could ship as a second instance of the bug.
    _LIST_KEY_HANDLED_KEYS = frozenset(
        {Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_Left, Qt.Key.Key_Right,
         Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space,
         Qt.Key.Key_PageUp, Qt.Key.Key_PageDown, Qt.Key.Key_Home, Qt.Key.Key_End,
         Qt.Key.Key_Period}
    ) | frozenset(_SORT_KEY_SHORTCUTS) | frozenset(_VIEW_MODE_SHORTCUTS)

    def __init__(self, db, config, player_instance=None, parent=None):
        super().__init__(parent)
        self.db              = db
        self.config          = config
        self.player_instance = player_instance

        self._active_workers = set()
        self._current_theme  = {}
        self._show_start     = None
        self._tag_filter_active: bool = False
        self._programmatic_search_update: bool = False
        self._sort_initialized = False
        # Set True at the end of showEvent's deferred _apply_view_mode re-run (see that
        # method's own comment: the FIRST show's viewport height/margin computation runs
        # before real layout has settled, so it's deliberately re-run one event-loop tick
        # later). Read by PanelManager._start_library_entry's List-mode slide-paint-
        # suppression grab, which must not run before this settles on a process's very
        # first Library open — confirmed live, 2026-09-25: grabbing before this re-run
        # landed captured the viewport 1px short, producing a visible pop at handoff once
        # the real (correctly-margined) viewport took over.
        self._first_show_geometry_settled = False
        # Keyboard-selection highlight: the flash is triggered ONLY from the list's key
        # handler (never from mouse selection), so mouse clicks never flash. Single fade anim,
        # restarted (stop+start) on each keyboard move so passes-through never stack.
        self._kbd_fade_anim = None
        # Separate quick-fade anim used only when the mouse hovers onto a different book than
        # the keyboard-selected one — cuts the hold short instead of retargeting the keyframed
        # anim above.
        self._kbd_quick_fade_anim = None

        # Keyboard/mouse hover coexistence (2026-09-18) — see _enter_kbdnav_hover_mode.
        self._kbdnav_hover_active = False
        self._kbdnav_hover_anchor = None
        self._kbdnav_hover_poll = QTimer(self)
        self._kbdnav_hover_poll.setInterval(_LIBRARY_KBDNAV_HOVER_POLL_MS)
        self._kbdnav_hover_poll.timeout.connect(self._on_kbdnav_hover_poll)

        # Row-by-row update while the Library is open (folder-watch spec 5.3): the paths a
        # scan changed, waiting for a quiet moment (see _poll_pending_changes).
        self._pending_paths: set = set()
        self._pending_reread: set = set()
        self._pending_poll = QTimer(self)
        self._pending_poll.setInterval(self._PENDING_POLL_MS)
        self._pending_poll.timeout.connect(self._poll_pending_changes)
        self._pending_poll_state = None
        self._pending_still_since = 0.0
        self._click_block_until = 0.0
        self._swallow_release = False              # a swallowed press's release is due
        self._layout_change_until = 0.0
        # The last pass's anchor (book id, its y, scrollbar value, current book id): reused by
        # the next pass while nothing moved, so a grid doesn't drift (_capture_anchor).
        self._kept_anchor = None
        # Whether the pointer is really over the list, from the viewport's own Enter, Leave
        # and mouse moves: on Wayland QCursor.pos() keeps its last value once the pointer
        # leaves the window (checked live 2026-12-23), so a position alone can't tell.
        self._pointer_in_list = False
        self._evict_sized_on_load: set = set()
        self._last_scrolled = 0.0                  # time.monotonic(), for at_rest
        # Books whose cover changed on disk, reloaded in place a few at a time.
        self._cover_reload_queue: list = []
        self._cover_reload_timer = QTimer(self)
        self._cover_reload_timer.setInterval(PRELOAD_INTERVAL_MS)
        self._cover_reload_timer.timeout.connect(self._drain_cover_reloads)
        self.last_row_update = None                # timings of the last pass, for tests

        self._setup_ui()
        self._resolve_theme_colors()
        self._setup_model_view()

        self._progress_timer = QTimer(self)
        self._progress_timer.setInterval(1000)
        self._progress_timer.timeout.connect(self.update_current_book_progress)

    # ── Theme ────────────────────────────────────────────────────────────────

    def _resolve_theme_colors(self):
        # Reads get_committed_theme() (2026-08-04, write-path confinement fix —
        # see review/Design_260804_write_path_confinement.md), NOT
        # get_current_theme()/get_active_theme()/get_displayed_theme(). Library
        # is invisible during any hover (Settings and Library are mutually
        # exclusive panels — see CLAUDE.md), so it must never be able to
        # observe one: this method's three callers (update_progress_bar_theme,
        # _on_view_mode_changed, refresh) are all ordinary UI events with no
        # relationship to a theme change, and the confinement-clean deferred-
        # restyle TAIL that drives update_progress_bar_theme only ever fires
        # with hover=False anyway (_schedule_deferred_restyle is gated `if not
        # hover` at its sole call site) — so no caller here ever legitimately
        # needs the hover-inclusive answer.
        main_win = self.parent() if hasattr(self.parent(), 'theme_manager') else self.window()
        if main_win and hasattr(main_win, 'theme_manager'):
            from ..themes import _resolve_theme
            self._current_theme = _resolve_theme(main_win.theme_manager.get_committed_theme())
            # TEMPORARY (2026-08-04) — tracing a reported divergence where Library's
            # grid/placeholder/row colors and the two combo-box arrows (see
            # [COMBO-ARROW-PAINT] in _ThemedComboBox.paintEvent above) showed
            # different, stale themes at once. This logs every WRITE to
            # self._current_theme; the paint probe logs every READ. Comparing
            # timestamps across both should show whether a paint ran against a
            # theme that was already stale by the time it painted, or whether the
            # write itself was already wrong (e.g. mid-hover-sweep). Remove once
            # confirmed/fixed.
            t = self._current_theme or {}
            logger.warning(
                f"[LIBRARY-THEME-WRITE] accent={t.get('accent')!r} "
                f"library_input_bg={t.get('library_input_bg')!r} "
                f"library_row_one={t.get('library_row_one')!r} "
                f"library_row_two={t.get('library_row_two')!r} "
                f"library_slider_fill={t.get('library_slider_fill')!r} "
                f"library_grid_bg={t.get('library_grid_bg')!r} "
                f"t={time.perf_counter():.6f}"
            )

    def update_progress_bar_theme(self) -> None:
        self._resolve_theme_colors()
        self._delegate.update_theme(self._current_theme)
        self._apply_view_mode(self._delegate._view_mode)
        self._list_view.viewport().update()

    # ── Sort combo ───────────────────────────────────────────────────────────

    def _init_sort_combo(self, saved_sort: str) -> None:
        """Populate sort_combo with the base options, restoring saved_sort."""
        self.sort_combo.blockSignals(True)
        self.sort_combo.clear()
        for display, key in [
            ("Title",      "Title"),
            ("Author",     "Author"),
            ("Duration",   "Duration"),
            ("Year",       "Year"),
            ("Last added", "Last Added"),
            ("Recent",     "Last Played"),
        ]:
            self.sort_combo.addItem(display, key)
        idx = self.sort_combo.findData(saved_sort)
        self.sort_combo.setCurrentIndex(idx if idx != -1 else self.sort_combo.findData("Title"))
        self.sort_combo.blockSignals(False)

    def _rebuild_sort_combo(self) -> None:
        """Rebuild sort_combo dynamically, adding Progress/Finished only when data exists."""
        first_call = not self._sort_initialized
        if first_call:
            current_key = self.config.get_library_sort_key()
            self._sort_initialized = True
        else:
            current_key = self.sort_combo.currentData()

        self.sort_combo.blockSignals(True)
        self.sort_combo.clear()

        has_prog     = self.db.has_books_with_progress(self.config.get_book_speed)
        has_finished = self.db.has_finished_books()

        options = [
            ("Title",      "Title"),
            ("Author",     "Author"),
            ("Duration",   "Duration"),
            ("Year",       "Year"),
            ("Last added", "Last Added"),
            ("Recent",     "Last Played"),
        ]
        if has_prog:
            options.insert(0, ("Progress", "Progress"))
        if has_finished:
            options.append(("Finished", "Finished"))

        for display, key in options:
            self.sort_combo.addItem(display, key)

        idx = self.sort_combo.findData(current_key)
        if idx == -1:
            idx = self.sort_combo.findData("Title")
            self.sort_combo.setCurrentIndex(idx)
            fallback_key = self.sort_combo.currentData()
            self._sort_ascending = self.__class__._SORT_DIRECTION_DEFAULTS.get(fallback_key, True)
            self.sort_dir_btn.setText("↑" if self._sort_ascending else "↓")
            self.config.set_library_sort_key(fallback_key)
            self.config.set_library_sort_ascending(self._sort_ascending)
        else:
            self.sort_combo.setCurrentIndex(idx)
            if first_call:
                self._sort_ascending = self.config.get_library_sort_ascending()
                self.sort_dir_btn.setText("↑" if self._sort_ascending else "↓")

        self.sort_combo.blockSignals(False)

    # ── Model / view setup ───────────────────────────────────────────────────

    def _setup_model_view(self):
        self._book_model = BookModel(db=self.db, parent=self)
        self._delegate   = BookDelegate(
            theme=self._current_theme,
            parent=self,
        )

        self._list_view = QListView(self)
        self._list_view.setModel(self._book_model)
        self._list_view.setItemDelegate(self._delegate)

        def _library_snap(v):
            dims = ITEM_DIMENSIONS.get(self._delegate._view_mode,
                                       ITEM_DIMENSIONS["3 per row"])
            h = dims["h"]
            return (v // h) * h if h > 0 else v

        scrollbar_jump.register_snap(
            self._list_view.verticalScrollBar(),
            _library_snap,
        )

        self._list_view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._list_view.setVerticalScrollMode(QListView.ScrollMode.ScrollPerPixel)
        self._list_view.setResizeMode(QListView.ResizeMode.Adjust)
        self._list_view.setViewMode(QListView.ViewMode.ListMode)
        self._list_view.setUniformItemSizes(True)
        self._list_view.setMouseTracking(True)
        # Qt's native drag-autoscroll (hasAutoScroll=True by default, 16px edge margin) was
        # firing purely from hover position (mouse near the top/bottom edge, no button held) —
        # confirmed live, 2026-07-10 — not from anything this app's code does explicitly (no
        # startAutoScroll/doAutoScroll call exists anywhere in this file). A pageStep-alignment
        # theory was tried first and had zero effect, ruling it out — the actual mechanism is
        # this native autoscroll API, unrelated to pageStep. Disabling it here removes the
        # unwanted nudge; scrollTo() (keyboard nav) and manual dragging the scrollbar itself
        # are unaffected, since neither goes through QAbstractItemView's autoscroll path.
        self._list_view.setAutoScroll(False)
        self._list_view.setContextMenuPolicy(Qt.CustomContextMenu)
        self._list_view.setFocusPolicy(Qt.StrongFocus)

        self._list_view.clicked.connect(self._on_item_clicked)
        self._list_view.customContextMenuRequested.connect(self._on_context_menu)
        self._list_view.entered.connect(self._on_view_entered)
        self._list_view.viewport().installEventFilter(self)
        # A scroll, or a sort or search (each a model reset), ends the kept anchor.
        self._list_view.verticalScrollBar().valueChanged.connect(self._drop_kept_anchor)
        self._book_model.modelReset.connect(self._drop_kept_anchor)
        self._list_view.verticalScrollBar().valueChanged.connect(self._load_visible_covers)
        scrollbar_jump.page_on_next_turn(self._list_view.verticalScrollBar())
        COVERS.set_limit(self.config.get_cover_memory_mb())
        COVERS.cell = self._current_sized_key_dims
        COVERS.in_use.append(self._ids_on_screen)
        self._list_view.viewport().setMouseTracking(True)
        self.main_layout.addWidget(self._list_view)
        self._delegate.set_viewport(self._list_view.viewport())

        # Keyboard navigation. Instance-monkeypatch idiom (same as search_field, below) — no
        # QListView subclass. Up/Down delegate to the native handler (BookModel has no flags()
        # override, so native selection-move works); Left/Right are hand-coded as ±1-column
        # moves in grid modes (native IconMode traversal was unreliable against our custom
        # sizeHint/uniform sizing) and are a no-op in single-column modes (1-per-row/List).
        # Enter/Space reuse the click path; Alt+Enter/Shift+Enter reuse the detail path
        # (Shift added 2026-09-10 as a synonym for Alt — Tags already accepts both for the
        # identical action; see _handle_thumb_grid_keys in tag_manager.py).
        def _list_key(e):
            key = e.key()
            mods = e.modifiers()
            if key in (Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_PageUp, Qt.Key.Key_PageDown,
                       Qt.Key.Key_Home, Qt.Key.Key_End):
                # PageUp/PageDown/Home/End: confirmed via live focus-trace (2026-07-10) that
                # these were NEVER actually no-ops — native QListView.keyPressEvent already
                # moves currentIndex correctly (verified: PageDown 0->16, PageUp 16->0, Home
                # 2->0, End 0->377). What looked like "nothing happens" was the SAME
                # setAutoScroll(False) gap already found and fixed for List-mode Up/Down
                # (_flash_keyboard_selection_list's scrollTo) — currentIndex jumped off-screen
                # with the viewport's scrollbar value never moving, so the highlighted row was
                # invisible. _on_keyboard_nav_moved's own flash methods (_flash_keyboard_selection
                # / _flash_keyboard_selection_list) already call scrollTo(index) for every mode,
                # so simply routing these four keys through the SAME path Up/Down already uses
                # is sufficient — no separate scroll-jump logic needed.
                QListView.keyPressEvent(self._list_view, e)
                self._on_keyboard_nav_moved()
            elif key in (Qt.Key.Key_Left, Qt.Key.Key_Right):
                if self._delegate._view_mode == "List":
                    # List mode has no adjacent column — Left/Right instead step the
                    # keyboard-selected row's title/author expand state (see
                    # _apply_list_expand_shortcut). Deliberately does NOT call
                    # _on_keyboard_nav_moved: this isn't a row-selection change, and that
                    # call's _on_view_left teardown would immediately clear the state just set.
                    self._apply_list_expand_shortcut(key)
                    return
                cols = ITEM_DIMENSIONS.get(self._delegate._view_mode, {}).get("cols", 1)
                if cols > 1:
                    self._move_selection_by(-1 if key == Qt.Key.Key_Left else 1)
                    self._on_keyboard_nav_moved()
                # else: no-op (single-column modes have no adjacent column)
            elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                idx = self._list_view.currentIndex()
                if not idx.isValid():
                    return
                if mods & (Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.ShiftModifier):
                    book = idx.data(ROLE_BOOK)
                    if book:
                        self.detail_requested.emit(book.path)
                else:
                    self._on_item_clicked(idx)
            elif key == Qt.Key.Key_Space:
                idx = self._list_view.currentIndex()
                if idx.isValid():
                    self._on_item_clicked(idx)
            elif key in self._SORT_KEY_SHORTCUTS:
                # Sort-field shortcut. Autorepeat guard scoped to THESE keys only (nav keys
                # above stay repeatable) — a held letter must not machine-gun the toggle.
                # Every path consumes the key (no fall-through), so an unhandled letter never
                # triggers QListView type-ahead or bubbles up to the global dispatcher.
                if not e.isAutoRepeat():
                    self._apply_sort_shortcut(key)
            elif key in self._VIEW_MODE_SHORTCUTS:
                # View-mode shortcut. Same autorepeat guard + always-consume rationale.
                if not e.isAutoRepeat():
                    self._apply_view_mode_shortcut(key)
            elif key == Qt.Key.Key_Period:
                # Jump to the exact middle row. Confirmed unbound everywhere (list keys, sort/
                # view-mode shortcut dicts, ShortcutDispatcher, and the search field's own
                # handler, which only special-cases Escape/Up/Down and passes '.' through as
                # ordinary text) before choosing it. Same autorepeat guard as the other
                # single-press shortcuts above; reuses _on_keyboard_nav_moved so the jump
                # scrolls into view and shows the keyboard highlight exactly like every other
                # nav key, in every view mode.
                if not e.isAutoRepeat():
                    self._move_selection_to_middle()
                    self._on_keyboard_nav_moved()
            else:
                QListView.keyPressEvent(self._list_view, e)
        self._list_view.keyPressEvent = _list_key

        # NOTE (2026-07-10): _list_view no longer has its own event()-level Tab/Backtab
        # interception. QAbstractItemView intercepts Tab in event() before keyPressEvent ever
        # sees it — that's still true — but the actual Tab-to-search-field handoff is now owned
        # entirely by MainWindow._handle_tab_escape (app.py), which runs from the app-wide
        # event filter BEFORE this widget's event() is reached, and already consumes every
        # Tab/Backtab press while Library is open and the list has focus. An event() override
        # here would just be dead code duplicating that logic in a second place.

        # Qt's native wheel scroll = wheelScrollLines() (a GLOBAL Qt setting, =3 on this
        # system) × singleStep() (= one row's height). That's a fixed 3-row jump per flick,
        # regardless of how many rows the viewport actually shows — confirmed live (screenshot
        # comparisons + direct observation, 2026-07-10) to be the root cause of the grid
        # appearing to "shift" by a couple px between scroll positions: repeated 3-row jumps
        # accumulate at a stride unrelated to the viewport's actual row capacity. Fix: each
        # flick scrolls by exactly the number of FULL rows visible on screen (5 for Square's
        # 477px/95px, ~17 for List's 477px/28px, etc.) — a fresh, fully-new screen of rows
        # every flick, instead of Qt's fixed-3-row default. sb.setValue() clamps to the real
        # [minimum, maximum] on its own (Qt's native behavior) — an earlier version of this
        # additionally snapped an overshoot to a row-aligned value SHORT of maximum(), which
        # silently made the true bottom of the list unreachable via wheel scroll (confirmed
        # live, 2026-07-10 — reverted). Reaching the actual top/bottom always wins over a
        # cosmetic boundary nudge.
        def _list_wheel(e):
            mode = self._delegate._view_mode
            dim = ITEM_DIMENSIONS.get(mode)
            cell_h = dim["h"] if dim else 0
            if cell_h <= 0:
                QListView.wheelEvent(self._list_view, e)
                return
            viewport_h = self._list_view.viewport().height()
            rows_per_screen = max(1, viewport_h // cell_h)
            step = rows_per_screen * cell_h
            delta = e.angleDelta().y()
            if delta == 0:
                return
            sb = self._list_view.verticalScrollBar()
            target = sb.value() - step if delta > 0 else sb.value() + step
            sb.setValue(target)
            e.accept()
        self._list_view.wheelEvent = _list_wheel

        saved_mode = self.style_combo.currentData()
        self._apply_view_mode(saved_mode)

    def _move_selection_by(self, delta: int) -> None:
        """Move the current selection by `delta` rows (used for Left/Right column moves in
        grid modes, and for Up/Down pressed from the search field). Clamped to the valid row
        range; no-op past either end. With no current selection yet, always lands on row 0
        regardless of direction, rather than skipping past it."""
        row_count = self._book_model.rowCount()
        if row_count == 0:
            return
        current = self._list_view.currentIndex()
        if not current.isValid():
            self._list_view.setCurrentIndex(self._book_model.index(0, 0))
            return
        new_row = max(0, min(row_count - 1, current.row() + delta))
        if new_row != current.row():
            self._list_view.setCurrentIndex(self._book_model.index(new_row, 0))

    def _move_selection_to_middle(self) -> None:
        """Jump the selection straight to the exact middle row of the (filtered) list — bound
        to `.` in _list_key. Integer-division midpoint (row_count // 2), same rounding a plain
        middle-index jump would use for either parity; no special-casing for odd/even counts."""
        row_count = self._book_model.rowCount()
        if row_count == 0:
            return
        self._list_view.setCurrentIndex(self._book_model.index(row_count // 2, 0))

    def _on_keyboard_nav_moved(self) -> None:
        """Common tail for every keyboard move (Up/Down/Left/Right/PageUp/PageDown/Home/End):
        suppress the mouse hover so only one highlight ever shows (reuses the same teardown the
        real mouse-Leave event uses, so List-mode hover-fade and the cover hover-overlay both
        clear correctly), then show the keyboard-selection highlight on the new current row.
        List mode reuses the mouse's own hover-fade mechanism (library_item_hover_color/_alpha,
        Fast/Normal/Slow/Off) instead of the generic tint the other modes use.

        Arms _enter_kbdnav_hover_mode() FIRST, as the very first thing any keyboard move does —
        this is the single choke point every keyboard-driven currentIndex change already routes
        through, so it's the correct (and only) place this needs to be called from."""
        self._enter_kbdnav_hover_mode()
        self._delegate._hover_book = None
        self._on_view_left()
        index = self._list_view.currentIndex()
        if self._delegate._view_mode == "List":
            self._flash_keyboard_selection_list(index)
        else:
            self._flash_keyboard_selection(index)

    def _flash_keyboard_selection_list(self, index) -> None:
        """List-mode keyboard highlight: drives the exact same on_list_hover_enter/leave calls
        a mouse hover would, so it fades in/out per the user's Hover fade setting
        (Fast/Normal/Slow/Off) using library_item_hover_color/_alpha — not a separate tint.
        _kbd_hover_path lives on the delegate (not the panel) since _paint_list_row reads it
        directly for the Off-mode instant-fill fallback.

        scrollTo is required here (mirrors _flash_keyboard_selection's own scrollTo) because
        _list_view.setAutoScroll(False) — set deliberately to kill an unwanted hover-driven
        autoscroll (see the setAutoScroll comment above) — also disables Qt's native
        keyboard-nav auto-scroll. Without an explicit scrollTo, Up/Down still moves the
        selection but the viewport never follows it once the selection moves off-screen.

        Also sets this row's INITIAL title/author expand state (_initial_list_expand_field):
        a row with a long title starts title-expanded the moment it becomes the keyboard
        selection, not only after an explicit Left press — this is called on every keyboard
        move (via _on_keyboard_nav_moved, which already cleared the PREVIOUS row's expand
        state through _on_view_left), so it's the correct single place to seed the new one."""
        if not index.isValid():
            return
        self._list_view.scrollTo(index)
        prev_path = self._delegate._kbd_hover_path
        book = index.data(ROLE_BOOK)
        self._delegate._kbd_hover_path = book.path if book else None
        if book:
            self._delegate.on_list_hover_enter(book.path)
            title_elided, _ = self._measure_list_field_elision(index, book)
            initial_field = _initial_list_expand_field(title_elided)
            self._delegate._kbd_expand_path = book.path if initial_field else None
            self._delegate._kbd_expand_field = initial_field
        if prev_path and prev_path != self._delegate._kbd_hover_path:
            self._delegate.on_list_hover_leave(prev_path)

    def _flash_keyboard_selection(self, index):
        """Show the keyboard-selection highlight on `index` at full strength, hold ~2s, then
        fade to 0 over ~450ms. One QVariantAnimation, restarted (stop+start) on each move so
        rapid arrowing shows a single continuous indicator on the current row (never stacks)."""
        if not index.isValid():
            return
        book = index.data(ROLE_BOOK)
        if not book:
            return
        self._delegate._kbd_selected_path = book.path
        self._list_view.scrollTo(index)

        if self._kbd_fade_anim is None:
            anim = QVariantAnimation(self)
            anim.setDuration(2450)
            # Hold at full for ~82% of the run, then fade to 0.
            anim.setKeyValueAt(0.0, 255)
            anim.setKeyValueAt(0.82, 255)
            anim.setKeyValueAt(1.0, 0)

            def _on_tick(value):
                self._delegate._kbd_alpha = int(value)
                self._delegate.parent().update()
            anim.valueChanged.connect(_on_tick)
            self._kbd_fade_anim = anim

        if self._kbd_quick_fade_anim is not None:
            self._kbd_quick_fade_anim.stop()
        self._kbd_fade_anim.stop()
        self._delegate._kbd_alpha = 255
        self._kbd_fade_anim.start()

    def _clear_keyboard_selection(self) -> None:
        """Drop the keyboard highlight instantly — no fade, no stacking with the mouse hover
        that's about to take over the same row."""
        if self._kbd_fade_anim is not None:
            self._kbd_fade_anim.stop()
        if self._kbd_quick_fade_anim is not None:
            self._kbd_quick_fade_anim.stop()
        self._delegate._kbd_selected_path = None
        self._delegate._kbd_alpha = 0
        self._delegate.parent().update()

    def _fade_out_keyboard_selection(self) -> None:
        """The mouse just moved onto a DIFFERENT book than the keyboard-selected one — cut
        straight to a quick fade-out from the current alpha instead of holding at full for the
        rest of the normal ~2s timer. Separate QVariantAnimation from the hold-then-fade one
        used by _flash_keyboard_selection, since retargeting a keyframed animation mid-flight
        would fight its own 0.82-breakpoint timeline."""
        if self._kbd_fade_anim is not None:
            self._kbd_fade_anim.stop()
        start_alpha = self._delegate._kbd_alpha
        if start_alpha <= 0:
            return

        if self._kbd_quick_fade_anim is None:
            anim = QVariantAnimation(self)

            def _on_tick(value):
                self._delegate._kbd_alpha = int(value)
                self._delegate.parent().update()
                if value <= 0:
                    self._delegate._kbd_selected_path = None
            anim.valueChanged.connect(_on_tick)
            self._kbd_quick_fade_anim = anim

        anim = self._kbd_quick_fade_anim
        anim.stop()
        anim.setDuration(max(1, int(450 * start_alpha / 255)))
        anim.setStartValue(start_alpha)
        anim.setEndValue(0)
        anim.start()

    def _release_focus_on_popup_close(self, combo: QComboBox) -> None:
        """Sort/view-mode dropdowns are deliberately mouse-only (no keyboard shortcut opens or
        drives them) — but by default a QComboBox keeps keyboard focus on itself after its
        popup closes, by ANY means (value picked, clicked away, Escape). Since the list's own
        arrow-key nav only runs while _list_view has focus, that stranded focus silently
        breaks keyboard navigation the moment either dropdown is touched once, with no
        recovery except clicking the list again. hidePopup() is Qt's own hook for "the popup
        just closed, regardless of how" — override it (same instance-monkeypatch idiom as
        search_field.keyPressEvent) to hand focus back to the list every time."""
        original_hide_popup = combo.hidePopup
        def _hide_popup():
            original_hide_popup()
            self._list_view.setFocus()
        combo.hidePopup = _hide_popup

    # ── Toolbar ──────────────────────────────────────────────────────────────

    def _setup_ui(self):
        self.setObjectName("library_panel")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(0, 0, 0, 0)

        self.top_bar_widget = QFrame()
        self.top_bar_widget.setObjectName("library_top_bar")
        self.top_bar_layout = QHBoxLayout(self.top_bar_widget)
        self.top_bar_layout.setContentsMargins(3, 13, 3, 6)
        self.top_bar_layout.setSpacing(3)

        self.sort_combo = _ThemedComboBox(self, closed_labels={"Last Added": "Added"})
        self.sort_combo.setObjectName("sort_combo")  # TEMPORARY (2026-08-04): so
        # [COMBO-ARROW-PAINT] can tell this apart from style_combo in the log.
        self.sort_combo.setFixedWidth(65)
        self.sort_combo.setFixedHeight(30)
        self._init_sort_combo(self.config.get_library_sort_key())
        self._sort_ascending   = self.config.get_library_sort_ascending()
        self._last_filter_mode = self.sort_combo.currentData()
        self.sort_combo.currentTextChanged.connect(self._on_sort_changed)
        self._release_focus_on_popup_close(self.sort_combo)
        self.sort_combo.view().setItemDelegate(_ComboItemDelegate(self, self.sort_combo.view()))

        self.sort_dir_btn = QPushButton("↑" if self._sort_ascending else "↓")
        self.sort_dir_btn.setFixedWidth(16)
        self.sort_dir_btn.setFixedHeight(26)
        self.sort_dir_btn.clicked.connect(self._toggle_sort_direction)

        self.style_combo = _ThemedComboBox(self)
        self.style_combo.setObjectName("style_combo")  # TEMPORARY (2026-08-04): see
        # sort_combo's matching setObjectName above.
        for key, options in VIEW_MODES:
            self.style_combo.addItem(random.choice(options), key)
        self.style_combo.setFixedWidth(94)
        saved_mode = self.config.get_library_view_mode()
        for i in range(self.style_combo.count()):
            if self.style_combo.itemData(i) == saved_mode:
                self.style_combo.setCurrentIndex(i)
                break
        self.style_combo.currentTextChanged.connect(self._on_view_mode_changed)
        self._release_focus_on_popup_close(self.style_combo)
        self.style_combo.view().setItemDelegate(_ComboItemDelegate(self, self.style_combo.view()))

        self.search_field = DragSafeLineEdit()
        self.search_field.setMaxLength(26)
        self.search_field.setPlaceholderText("search #tag")
        # No tooltip listing the search operators: the full set needs eight rows, which in a
        # 300px-wide window either spills outside the app or covers the library behind it.
        # The operator reference lives in Settings > Library instead (and in KEYBINDINGS.md).
        #
        # Caps year expressions at 4 digits per number. Only constrains strings starting with
        # <, > or = — every other filter type passes through untouched.
        self.search_field.setValidator(_YearFilterValidator(self.search_field))
        self.search_field.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        def _on_search_right_click(_pos):
            self.search_field.clear()
            self._explicit_filter_text = ""
        self.search_field.customContextMenuRequested.connect(_on_search_right_click)
        self.search_field.setFixedWidth(63)
        self.search_field.setFixedHeight(30)
        self.search_field.textChanged.connect(self._on_search_changed)
        _original_focus = self.search_field.focusInEvent
        def _on_search_focus(event):
            # Left-click (or any focus-in) while a click-filter (tag or author/narrator/year)
            # is showing reverts to the user's last explicitly-set text, same as re-clicking the
            # active source or reopening the library — NOT a clear to "". Right-click keeps its
            # separate, deliberate nuke-to-empty behavior (_on_search_right_click), unaffected.
            self.clear_tag_filter_if_active()
            _original_focus(event)
        self.search_field.focusInEvent = _on_search_focus
        def _search_key(e):
            key = e.key()
            if key == Qt.Key.Key_Escape:
                self.search_field.clear()
                self.search_field.clearFocus()
            elif key in (Qt.Key.Key_Down, Qt.Key.Key_Up):
                # Left/Right stay native (text-cursor movement within the field). Up/Down
                # instead move the book selection by one and hand focus to the list
                # immediately, so the books start navigating right away.
                self._move_selection_by(1 if key == Qt.Key.Key_Down else -1)
                self._list_view.setFocus()
                self._on_keyboard_nav_moved()
            else:
                QLineEdit.keyPressEvent(self.search_field, e)
        self.search_field.keyPressEvent = _search_key

        # Tab/Backtab do NOT reach keyPressEvent above — confirmed live via a focus-trace,
        # 2026-07-10: a real Tab press with the search field focused never logged a single
        # [_search_key] call, even with an unconditional log at the top of the function,
        # across two full traces. Same shape as the earlier QListView Tab-eating bug (Session
        # 3): the real, OS-delivered key event is handled before keyPressEvent ever runs — for
        # QLineEdit specifically, an isolated synthetic sendEvent() test did NOT reproduce this
        # (keyPressEvent ran fine there), so whatever intercepts it is specific to this app's
        # real dispatch chain, not a universal QLineEdit quirk — but the live symptom (focus
        # falling through to Qt's native chain, landing on the unnamed Back button next) is the
        # same regardless of the exact mechanism. Fix: intercept at event(), same as
        # _list_view's Tab handling, filtered strictly to KeyPress + Tab/Backtab so no other key
        # or event type is affected.
        #
        # Tab clears focus entirely (a "nothing focused" state) rather than moving to the
        # list — MainWindow._handle_tab_escape returns focus to search_field on a further Tab
        # from that state, and separately hands focus to the list on an arrow key from that
        # state (see app.py). This is deliberately NOT a search<->list two-way toggle: tabbing
        # to the list used to call scrollTo(currentIndex()) via _flash_keyboard_selection, and
        # since mouse hover also sets currentIndex() (see _on_view_entered), tabbing while the
        # mouse happened to be hovering a partially-visible book silently scrolled the list to
        # show it — a surprise, since the user only pressed Tab, not an arrow. Confirmed live,
        # 2026-07-10, and fixed by removing Tab as a path to the list altogether; arrow keys
        # remain the only way to reach/navigate the list, which is fine since an arrow press
        # already reads as an intentional navigation gesture (the user's own framing).
        _original_search_event = self.search_field.event
        def _search_event(e):
            if e.type() == QEvent.Type.KeyPress and e.key() in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
                self.search_field.clearFocus()
                return True
            return _original_search_event(e)
        self.search_field.event = _search_event

        if self.config.get_persist_filter_enabled():
            _saved = self.config.settings.value("persisted_filter", "")
            if _saved:
                self.search_field.blockSignals(True)
                self.search_field.setText(_saved)
                self.search_field.blockSignals(False)

        # The user's real, explicitly-set filter text (typed, or right-click-cleared) — what a
        # click-filter toggle-off reverts TO, as opposed to always reverting to "". Initialized
        # from whatever the field holds at this point (respecting "Persist search filter" above,
        # unchanged); updated only by genuine user edits, never by a click-originated set_search.
        self._explicit_filter_text = self.search_field.text()

        self.back_button = QPushButton("Back")
        self.back_button.setFixedHeight(28)
        self.back_button.clicked.connect(self.back_requested.emit)

        self.top_bar_layout.addWidget(self.sort_combo)
        self.top_bar_layout.addWidget(self.sort_dir_btn)
        self.top_bar_layout.addWidget(self.style_combo)
        self.top_bar_layout.addWidget(self.search_field)
        self.top_bar_layout.addWidget(self.back_button)
        self.main_layout.addWidget(self.top_bar_widget)

    # ── QListView slots ──────────────────────────────────────────────────────

    def _on_item_clicked(self, index):
        book = index.data(ROLE_BOOK)
        if not book:
            return
        if self._delegate.pending_field_filter:
            field, value, src_path = self._delegate.pending_field_filter
            self._delegate.pending_field_filter = None
            # A pending target belongs to the click that armed it and to no other. It is armed
            # in BookDelegate.editorEvent (which cannot apply the filter itself — the search
            # field and _explicit_filter_text live here, on the panel) and consumed here, on the
            # QListView.clicked that follows. If the book this handler resolved is not the book
            # the hit-test ran against, the target has outlived its click: drop it and treat the
            # event as the ordinary book-selection click it is.
            #
            # Backstop, not the primary fix — editorEvent's left-button guard is what stops
            # right-clicks arming orphans in the first place. Kept because nothing else
            # structurally prevents a target from outliving its click.
            if src_path != book.path:
                logger.debug("dropping stale field-filter target %r=%r (armed on %s, "
                             "consumed on %s)", field, value, src_path, book.path)
                self.book_selected.emit(book.path)
                return
            # Year -> the exact-year operator; author -> the author-scoped operator. Both exist
            # because a bare value collides with the other fields: a bare '1984' also matches
            # any title containing "1984", and a bare 'james baldwin' matches both the
            # biography (title) and the novel (author).
            #
            # Narrator stays BARE deliberately — there is no narrator operator. The collision it
            # would solve (an author who also narrates) is real but rare, and a whole operator
            # earning its place on that alone was not worth it. Consequence, accepted: an author
            # click yields '@Name' and a narrator click yields 'Name'.
            if field == "year":
                target = f"={value}"
            elif field == "author":
                target = f"@{value}"
            else:
                target = value
            # The search field has a maxLength, so set_search(target) may store a truncated
            # string. Compare toggle-off against what the field will ACTUALLY hold (target
            # truncated the same way), else a value longer than maxLength never matches on the
            # second click and re-sets instead of clearing (e.g. a 27-char translator credit
            # against a 26-char limit).
            max_len = self.search_field.maxLength()
            stored_target = target[:max_len] if max_len > 0 else target
            if self.search_field.text() == stored_target:
                # Toggle-off: revert to the user's last explicitly-set text, not "". set_search
                # always marks _tag_filter_active True (it's built for the "just applied a click
                # filter" case); override it False right after — the field now shows real user
                # text again, not a click override, so a later focus-click must NOT wipe it.
                self.set_search(self._explicit_filter_text)
                self._tag_filter_active = False
            else:
                self.set_search(target)
            return
        live_pos = index.data(ROLE_LIVE_POS) or 0.0
        live_dur = index.data(ROLE_LIVE_DUR) or 0.0
        if live_pos > 0 and live_dur > 0:
            # Check if click was on time rect via delegate
            if self._delegate.last_event_was_toggle:
                self._delegate.last_event_was_toggle = False
                return
        self.book_selected.emit(book.path)

    def _on_context_menu(self, pos):
        index = self._list_view.indexAt(pos)
        if not index.isValid():
            return
        book = index.data(ROLE_BOOK)
        if book:
            self.detail_requested.emit(book.path)

    def _enter_kbdnav_hover_mode(self):
        """Call at the start of every keyboard-driven currentIndex change (Up/Down/PageUp/
        PageDown/Home/End/Left/Right/'.' in _list_key). Arms the anchor at the cursor's CURRENT
        position and silences `_on_view_entered` until the poll below finds the mouse has
        genuinely moved — ported verbatim (same constants' spirit, same two-part test) from
        StatsRowListView's own _enter_kbdnav_hover_mode/_on_kbdnav_hover_poll (stats_panel.py),
        the proven fix for the identical bug there: Qt's QAbstractItemView fires `entered`
        whenever content scrolls under a stationary cursor — exactly what scrollTo() does on
        every keyboard page/line move — and there is no way to tell that apart from a genuine
        mouse move from inside the `entered` handler itself. Reported live here (2026-09-08) as
        "if the mouse is hovering and stationary over any row that is not the first or last,
        that row is visited after pressing up/down... some other row, it jumps there, making
        you have to press PgDn twice" — a stationary mouse's `entered` re-fire on scroll was
        overriding the keyboard's own setCurrentIndex on the very same keypress.

        Idempotent: repeated keyboard presses just keep re-anchoring to "here, right now,"
        which is exactly what should happen — a cursor that has already drifted (but not far
        enough to reclaim) doesn't get a free pass on the next comparison."""
        self._kbdnav_hover_active = True
        self._kbdnav_hover_anchor = QCursor.pos()
        if not self._kbdnav_hover_poll.isActive():
            self._kbdnav_hover_poll.start()

    def _exit_kbdnav_hover_mode(self):
        self._kbdnav_hover_active = False
        self._kbdnav_hover_anchor = None
        self._kbdnav_hover_poll.stop()

    def _on_kbdnav_hover_poll(self):
        """Hand hover back to the mouse only once it has both moved past jitter tolerance AND
        is genuinely resting over a real, different row — mirrors StatsRowListView's own poll
        (and MainWindow._on_kbdnav_cursor_poll before it) so "moved a couple px across dead
        space" can't silently steal the highlight back mid-arrow-press."""
        anchor = self._kbdnav_hover_anchor
        if anchor is None:
            self._kbdnav_hover_poll.stop()
            return
        pos = QCursor.pos()
        if (abs(pos.x() - anchor.x()) < _LIBRARY_KBDNAV_HOVER_JITTER_PX
                and abs(pos.y() - anchor.y()) < _LIBRARY_KBDNAV_HOVER_JITTER_PX):
            return  # hasn't left its resting spot yet
        viewport = self._list_view.viewport()
        viewport_pos = viewport.mapFromGlobal(pos)
        if not viewport.rect().contains(viewport_pos):
            return  # moved, but off this list entirely — keyboard keeps the highlight
        index = self._list_view.indexAt(viewport_pos)
        if not index.isValid():
            return  # moved, but over dead space within the viewport — same reasoning
        self._exit_kbdnav_hover_mode()
        self._on_view_entered(index)

    def _on_view_entered(self, index):
        # Silenced while keyboard mode is active — see _enter_kbdnav_hover_mode's docstring.
        # `entered` fires on both genuine mouse movement AND a scrollTo-triggered synthetic
        # re-evaluation, with no reliable way to tell those apart from inside this handler;
        # _on_kbdnav_hover_poll is the only path that can hand hover back to the mouse while
        # keyboard mode is active. Once it's off, this is authoritative again, same as always.
        if self._kbdnav_hover_active:
            return
        # Rows moving under a pointer that has left the window still fire `entered` at its
        # last known position: no hover from that (Pryme, 2026-12-23, copying in Dolphin).
        if not self._pointer_in_list:
            return
        book = index.data(ROLE_BOOK)
        prev_path = getattr(self, '_hovered_book_path', None)
        self._hovered_book_path = book.path if book else None
        self._book_model.set_hovered(book.id if book else None)
        if book:
            self._delegate.on_hover_enter(book.path)
            self._delegate.on_list_hover_enter(book.path)
        if prev_path and prev_path != self._hovered_book_path:
            self._delegate.on_list_hover_leave(prev_path)
        # The mouse just started hovering a book — the keyboard highlight must yield rather
        # than stack with it. Same book: drop the keyboard highlight instantly, no double
        # render. Different book: don't hold at full for the rest of its ~2s timer — cut
        # straight to the fade-out leg so it visibly recedes right away.
        if book and self._delegate._kbd_selected_path is not None:
            if book.path == self._delegate._kbd_selected_path:
                self._clear_keyboard_selection()
            else:
                self._fade_out_keyboard_selection()
        # List mode: the mouse's own on_list_hover_enter call just above already reassigned
        # _list_hovered_path to this book, so the shared fade timer will fade out the
        # keyboard's entry on its own (anything that isn't _list_hovered_path fades out) when
        # fade mode is active. When Off, on_list_hover_enter/leave are no-ops (Off has no fade
        # trail) — that's fine since the Off-mode instant-fill fallback is book.path ==
        # _kbd_hover_path, and clearing it here means the keyboard's stale row stops being
        # filled the instant the mouse takes over. Either way, just forget our bookkeeping so a
        # later keyboard move doesn't call on_list_hover_leave on a path the mouse already took.
        if self._delegate._kbd_hover_path is not None:
            self._delegate._kbd_hover_path = None
            self._list_view.viewport().update()
        # Mouse hover is also the real selection (currentIndex), not just a visual overlay —
        # a single source of truth for "which book is highlighted." Without this, Enter/
        # Alt+Enter could act on a stale keyboard-selected book while the user is visibly
        # hovering a different one with the mouse, and a later arrow press would jump from
        # that stale position instead of resuming from where the mouse left off. Safe to set
        # unconditionally: the view is entirely delegate-painted and never reads
        # option.state & QStyle.State_Selected, so this only updates the logical current row,
        # not any native selection visual.
        if book and self._list_view.currentIndex() != index:
            self._list_view.setCurrentIndex(index)

    def _on_view_left(self):
        prev_path = getattr(self, '_hovered_book_path', None)
        self._hovered_book_path = None
        self._book_model.set_hovered(None)
        self._delegate.on_hover_leave()
        if prev_path:
            self._delegate.on_list_hover_leave(prev_path)
        # Keyboard-driven List-mode title/author expand (see _list_key's List Left/Right
        # branch and _flash_keyboard_selection_list's initial-state seed) is scoped to a
        # single row and must never persist once that row stops being the keyboard selection.
        # _on_view_left is the shared funnel for both a real mouse leave and keyboard row
        # navigation (_on_keyboard_nav_moved calls it on every Up/Down, right before
        # _flash_keyboard_selection_list re-seeds the NEW row's own initial state), so
        # clearing here covers both without a second teardown path.
        if self._delegate._kbd_expand_path is not None:
            self._delegate._kbd_expand_path = None
            self._delegate._kbd_expand_field = None
            self._list_view.viewport().update()

    def _click_block_swallows(self, event) -> bool:
        """The 0.5 s after a row update moved visible rows: a press is swallowed, and so is
        its release, whenever it comes. A release let through on its own, after the window,
        could arm a click-to-filter on an author's name for the next click (Pryme,
        2026-12-23). A release whose press got through is never swallowed, and a press that
        gets through clears a release still due: if the swallowed press's release never
        arrived, the next real click must not lose its release."""
        kind = event.type()
        if kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick):
            if time.monotonic() < self._click_block_until:
                self._swallow_release = True
                return True
            self._swallow_release = False
            return False
        if kind == QEvent.Type.MouseButtonRelease and self._swallow_release:
            self._swallow_release = False
            return True
        return False

    def eventFilter(self, obj, event):
        if obj is self._list_view.viewport():
            if self._click_block_swallows(event):
                return True        # the rows just moved under the pointer (spec 5.3)
            if event.type() == QEvent.Type.Enter:
                self._pointer_in_list = True
            elif event.type() == QEvent.Type.MouseMove:
                self._pointer_in_list = True
                pos = event.position().toPoint()
                self._delegate._hover_pos = pos
                idx = self._list_view.indexAt(pos)
                if idx.isValid():
                    book = idx.data(ROLE_BOOK)
                    # Cache the hovered book so the scroll-tick cursor refresh (_advance_scroll)
                    # can re-test the target under a stationary pointer as the marquee moves.
                    self._delegate._hover_book = book
                    if book:
                        self._delegate.on_hover_move(book.path, pos)
                    self._list_view.update(idx)
                    opt = QStyleOptionViewItem()
                    self._delegate.initStyleOption(opt, idx)
                    opt.rect = self._list_view.visualRect(idx)
                    hit = self._delegate._time_label_rect(opt, idx)
                    has_progress = book and book.shows_progress
                    # Hand only over a real filter target — for a multi-value author/narrator
                    # that means over a name, NOT over the separator gap between names (a dead
                    # zone that clicks through to normal selection).
                    field_target = book and self._delegate._field_filter_target_at(book, pos, opt)
                    if (hit and hit.contains(pos) and has_progress) or field_target:
                        self._list_view.viewport().setCursor(Qt.PointingHandCursor)
                    else:
                        self._list_view.viewport().setCursor(Qt.ArrowCursor)
                else:
                    self._list_view.viewport().setCursor(Qt.ArrowCursor)
                    self._delegate._hover_book = None
            elif event.type() == QEvent.Type.Resize:
                self._kept_anchor = None
            elif event.type() == QEvent.Type.Leave:
                self._pointer_in_list = False
                self._list_view.viewport().setCursor(Qt.ArrowCursor)
                self._delegate._hover_book = None
                self._on_view_left()
            elif event.type() == QEvent.Type.Wheel:
                # A manually DRAGGED scrollbar handle can rest off the row pitch (unlike a
                # right-click jump, which the scrollbar_jump.py registry already snaps — see
                # _library_snap in _setup_model_view). Native QListView wheel scrolling only
                # ever applies a relative delta, so an off-pitch starting position persists
                # through every subsequent flick instead of self-correcting, unlike the Tags
                # panel's own wheel handler (tag_manager.py's _tag_rows_wheel), which already
                # rounds its result to the nearest pitch every time. Reported live, 2026-08-12.
                # Let native scrolling run first (this does NOT change the existing per-notch
                # amount), then round the RESULT to the nearest row boundary on the next
                # event-loop tick — the corrected value isn't available yet inside this filter,
                # since eventFilter runs BEFORE QAbstractItemView applies its own scroll.
                mode = self._delegate._view_mode
                dim = ITEM_DIMENSIONS.get(mode, ITEM_DIMENSIONS["3 per row"])
                h = dim["h"]
                bar = self._list_view.verticalScrollBar()

                def _snap_after_native_scroll(bar=bar, h=h):
                    if h <= 0:
                        return
                    v = bar.value()
                    snapped = round(v / h) * h
                    snapped = max(bar.minimum(), min(bar.maximum(), snapped))
                    if snapped != v:
                        bar.setValue(snapped)

                QTimer.singleShot(0, _snap_after_native_scroll)
        return super().eventFilter(obj, event)



    # ── View mode ────────────────────────────────────────────────────────────

    def _apply_view_mode(self, mode: str) -> None:
        self._delegate.set_view_mode(mode)
        dim = ITEM_DIMENSIONS.get(mode, ITEM_DIMENSIONS["3 per row"])
        # Reset first, unconditionally, so a margin applied for a PREVIOUS mode never leaks
        # into this one — the Square-only correction below re-applies it fresh each time.
        self._list_view.setViewportMargins(0, 0, 0, 0)
        if mode in ("3 per row", "2 per row", "Square"):
            self._list_view.setViewMode(QListView.ViewMode.IconMode)
            self._list_view.setGridSize(QSize(dim["w"], dim["h"]))
            self._list_view.setSpacing(0)
            c = self._delegate._grid_bg
            self._list_view.viewport().setStyleSheet(
                f"background-color: rgb({c.red()},{c.green()},{c.blue()});"
            )
        else:
            self._list_view.setViewMode(QListView.ViewMode.ListMode)
            self._list_view.setGridSize(QSize())
            self._list_view.viewport().setStyleSheet("")
        if mode == "Square":
            # The scrollbar's maximum() is content_height - viewport_height, and content_height
            # is ALWAYS an exact multiple of cell_h (rows tile edge-to-edge with no spacing) —
            # so the only source of a non-row-aligned maximum() is the viewport height itself
            # not being a clean multiple of cell_h. That's a STRUCTURAL fix, not a per-scroll
            # clamp: push the leftover remainder into a top viewport margin (absorbed into the
            # existing top gutter, same idea as the earlier right-edge gutter fix) so the
            # viewport height becomes an exact multiple of cell_h — maximum() % cell_h is then
            # ALWAYS 0, for any list length, permanently, with no snapping/clamping needed
            # anywhere else — unlike the reverted _snap_scroll_to_row approach, which only
            # relocated the problem and broke reachability instead of removing it. Read the
            # viewport height AFTER the reset above (never hardcode the 477 baseline — it
            # depends on this app's fixed window/toolbar layout, which this code shouldn't need
            # to know about directly).
            cell_h = dim["h"]
            viewport_h = self._list_view.viewport().height()
            remainder = viewport_h % cell_h
            if remainder:
                self._list_view.setViewportMargins(0, remainder, 0, 0)
        elif mode == "2 per row":
            # Flat 3px top push (was 9px, 2026-07-10) — matches cell_h=237 (see
            # ITEM_DIMENSIONS), computed so 2*237+3=477 exactly: a full 2 rows with no leftover
            # for a 3rd-row sliver, and a near-flush top gutter matching Square's own ~2-3px
            # (see the Square branch above). Kept as a flat push (not derived at runtime from
            # cell_h/viewport arithmetic) per the established precedent in this codebase — the
            # user found precise runtime calculation for this mode kept coming out wrong in
            # earlier attempts and asked for a plain, live-eyeballed nudge instead.
            self._list_view.setViewportMargins(0, 3, 0, 0)
        elif mode == "3 per row":
            # Flat 2px top push, same idiom as 2-per-row's flat 9px above (eyeballed against
            # the running app, not derived from remainder arithmetic). Copying Square's
            # top=0/bottom=4 _GRID_MARGINS shape (2026-07-10) shifted 3-per-row's grid start
            # up 2px relative to Square (matches the old top=2 margin's contribution disappearing)
            # — confirmed live; this widens the toolbar-to-grid gap by the same 2px to bring it
            # back down to the prior visual starting point.
            self._list_view.setViewportMargins(0, 2, 0, 0)
        elif mode == "List":
            # Same structural fix as Square (see the comment above): row_h=28 doesn't evenly
            # divide the live viewport height, so the scrollbar's bottom-resting position
            # lands 1px off a clean row boundary relative to the top position — confirmed by
            # the user via overlaid top/bottom screenshots (2026-07-10). Absorbing the
            # remainder into a top margin makes viewport_h % row_h == 0 for any window size,
            # not just today's numbers.
            cell_h = dim["h"]
            viewport_h = self._list_view.viewport().height()
            remainder = viewport_h % cell_h
            if remainder:
                self._list_view.setViewportMargins(0, remainder, 0, 0)

    def _on_view_mode_changed(self, _):
        self._layout_change_until = time.monotonic() + 0.5   # row updates wait (spec 5.3)
        self._kept_anchor = None
        mode = self.style_combo.currentData()
        self.config.set_library_view_mode(mode)
        self._resolve_theme_colors()

        # Capture the topmost visible book BEFORE the layout changes, as a plain index into
        # the filtered list. Content-anchored, NOT geometry-anchored: carrying the scrollbar's
        # raw pixel value() across the switch (Qt's default) lands it on a different book per
        # mode because each mode's total scroll range differs — the same pixel offset is a
        # different fraction of a different range (top/0 is the only range-independent value,
        # which is why it was the one case that "just worked"). A list index is stable across
        # the switch by construction: a mode change never reorders or refilters _filtered.
        top_row = self._first_visible_row()

        self._apply_view_mode(mode)
        self._book_model.set_hovered(None)

        self._list_view.reset()

        def _after_reset(_attempt=0):
            first_idx = self._book_model.index(0, 0)
            if first_idx.isValid() and self._list_view.visualRect(first_idx).isEmpty() and _attempt < 5:
                QTimer.singleShot(50, lambda: _after_reset(_attempt + 1))
                return
            # Restore the same book to the top now that the new mode's layout exists. scrollTo
            # clamps a too-large index gracefully (e.g. a near-bottom grid row that has no
            # equivalent in a shorter-range mode). top_row is None only if the layout wasn't
            # ready at capture time; index 0 / None both effectively leave the view at the top,
            # matching today's behavior for the scroll-to-top case (no regression there).
            if top_row is not None and 0 <= top_row < self._book_model.rowCount():
                idx = self._book_model.index(top_row, 0)
                if idx.isValid():
                    self._list_view.scrollTo(idx, QListView.ScrollHint.PositionAtTop)
            self._load_visible_covers()

        QTimer.singleShot(0, _after_reset)

    # ── Data / refresh ───────────────────────────────────────────────────────

    def refresh(self, force=False):
        import time
        _t0 = time.perf_counter()
        logger.debug(f"[STUTTER-TRACE] t={_t0:.6f} LibraryPanel.refresh: ENTRY")
        self._kept_anchor = None
        self._resolve_theme_colors()
        self._rebuild_sort_combo()
        # Sync model's filter/sort state from UI without triggering a reset, then
        # reload books with a layoutChanged so the view keeps its scroll position.
        sort_key  = self.sort_combo.currentData()
        ascending = getattr(self, '_sort_ascending', True)
        self._book_model._filter_text   = self.search_field.text().lower().strip()
        self._book_model._sort_field    = SORT_KEY_MAP.get(sort_key, "title")
        self._book_model._sort_direction = "ascending" if ascending else "descending"
        self.config.set_library_sort_key(sort_key)
        self.config.set_library_sort_ascending(ascending)

        # Fetch books once and pass them to the model
        _t_fetch0 = time.perf_counter()
        books = self.db.get_all_books()
        logger.debug(f"[STUTTER-TRACE] t={time.perf_counter():.6f} LibraryPanel.refresh: "
                     f"get_all_books() returned {len(books)} books in "
                     f"{(time.perf_counter()-_t_fetch0)*1000:.1f}ms")
        for book in books:
            book.speed = self.config.get_book_speed(book.id) or 1.0

        self._book_model.set_finished_dates(self.db.get_finished_book_data())
        _t_setbooks0 = time.perf_counter()
        self._book_model.set_books(books)
        logger.debug(f"[STUTTER-TRACE] t={time.perf_counter():.6f} LibraryPanel.refresh: "
                     f"set_books() took {(time.perf_counter()-_t_setbooks0)*1000:.1f}ms "
                     f"rowCount={self._book_model.rowCount()}")
        self._refresh_search_match_state()

        def _after_covers(_attempt=0):
            first_idx = self._book_model.index(0, 0)
            if first_idx.isValid() and self._list_view.visualRect(first_idx).isEmpty() and _attempt < 5:
                logger.debug(f"[STUTTER-TRACE] t={time.perf_counter():.6f} LibraryPanel.refresh: "
                             f"_after_covers attempt={_attempt} visualRect empty, retrying")
                QTimer.singleShot(50, lambda: _after_covers(_attempt + 1))
                return
            logger.debug(f"[STUTTER-TRACE] t={time.perf_counter():.6f} LibraryPanel.refresh: "
                         f"_after_covers attempt={_attempt} calling _load_visible_covers")
            self._load_visible_covers()

        QTimer.singleShot(0, _after_covers)
        logger.debug(f"[STUTTER-TRACE] t={time.perf_counter():.6f} LibraryPanel.refresh: "
                     f"EXIT (sync part) total={(time.perf_counter()-_t0)*1000:.1f}ms")


    # ── Row-by-row update while open (folder-watch spec 5.3) ─────────────────

    _PENDING_POLL_MS = 100
    _POINTER_STILL_S = 2.0       # Pryme 2026-12-23: apply once the pointer has been still 2 s
    _CLICK_BLOCK_S = 0.5         # ...and ignore clicks for 0.5 s after visible rows moved

    def queue_scan_changes(self, changes: dict) -> None:
        """A scan changed books while the Library is open. Keep the paths and apply them at
        the next quiet moment, row by row (BookModel.sync_filtered), instead of a reset."""
        for key in ("inserted", "reread", "unflagged", "flagged"):
            self._pending_paths.update(changes.get(key, ()))
        for triple in changes.get("relinked", ()):
            self._pending_paths.update(triple[1:3])
        self._pending_reread.update(changes.get("reread", ()))
        if self._pending_paths and not self._pending_poll.isActive():
            self._pending_poll_state = None
            self._pending_poll.start()

    def apply_rereads_closed(self, paths) -> None:
        """Re-read books while the Library is closed: update just their rows now, row by row
        as the open Library does, so its next slide-in shows them current without a full
        refresh (round F item 3)."""
        if self.isVisible() or not paths:
            return
        self.queue_scan_changes({"reread": list(paths)})
        self._apply_pending_changes()

    def take_pending_changes(self) -> bool:
        """Drop changes that never got applied (the Library closed first); True if there
        were any, so the caller refreshes the closed list the usual way."""
        had = bool(self._pending_paths)
        self._pending_paths.clear()
        self._pending_reread.clear()
        self._pending_poll.stop()
        return had

    def _pointer_pos_in_list(self):
        """The pointer's position in the list's viewport, or None when it isn't over the
        list (or something such as Book Detail covers the list there). Only while the
        viewport has the pointer (_pointer_in_list): on Wayland QCursor.pos() is the last
        position inside the window, wherever the pointer is now."""
        vp = self._list_view.viewport()
        if not self._pointer_in_list or not vp.isVisible():
            return None
        g = QCursor.pos()
        p = vp.mapFromGlobal(g)
        if not vp.rect().contains(p):
            return None
        w = QApplication.widgetAt(g)
        if w is not None and w is not vp and not vp.isAncestorOf(w):
            return None
        return p

    def _row_update_blocked(self) -> bool:
        """Not during an animation or while the list is being handled (plan, "Nothing during
        an animation")."""
        if getattr(self, '_is_animating', False) or self._ui_busy():
            return True
        if QApplication.mouseButtons() != Qt.MouseButton.NoButton:
            return True
        if self._list_view.verticalScrollBar().isSliderDown():
            return True
        if self.sort_combo.view().isVisible() or self.style_combo.view().isVisible():
            return True
        return time.monotonic() < self._layout_change_until

    def _poll_pending_changes(self) -> None:
        if not self._pending_paths:
            self._pending_poll.stop()
            return
        if not self.isVisible():
            return
        now = time.monotonic()
        if self._row_update_blocked():
            self._pending_poll_state = None
            return
        pos = self._pointer_pos_in_list()
        state = (QCursor.pos() if pos is not None else None,
                 self._list_view.verticalScrollBar().value())
        if state != self._pending_poll_state:
            self._pending_poll_state = state
            self._pending_still_since = now
            return
        still = now - self._pending_still_since
        if still >= (self._POINTER_STILL_S if pos is not None else 0.0):
            self._apply_pending_changes()

    def _current_book_id(self):
        cur = self._list_view.currentIndex()
        book = cur.data(ROLE_BOOK) if cur.isValid() else None
        return book.id if book else None

    def _drop_kept_anchor(self, *_):
        self._kept_anchor = None

    def _keep_anchor(self, anchor) -> None:
        """After a pass: remember the anchor it used, with the scrollbar value and current
        book it left, for the next pass."""
        at_top, book_id, y = anchor
        if at_top or book_id is None:
            self._kept_anchor = None
            return
        self._kept_anchor = (book_id, y, self._list_view.verticalScrollBar().value(),
                             self._current_book_id())

    def _capture_anchor(self):
        """(at_top, book_id, y): the book to keep in place. The pointer's book, else the
        last pass's anchor while nothing has moved since, else the current book if visible,
        else the first visible one. A list scrolled to the top stays at the top whatever the
        anchor (Pryme: else a new book in "Last added" lands out of sight above).

        The kept anchor stops a grid drifting: after a book is added above, the first
        visible book is a different one, so picking it afresh moved the view a row per
        add-and-remove cycle (Pryme, 2026-12-23: 39, 36, 33, 30 in 3 per row)."""
        view = self._list_view
        sb = view.verticalScrollBar()
        at_top = sb.value() <= sb.minimum()
        idx = None
        pos = self._pointer_pos_in_list()
        if pos is not None:
            idx = view.indexAt(pos)
        if (idx is None or not idx.isValid()) and self._kept_anchor is not None:
            k_id, k_y, k_sb, k_cur = self._kept_anchor
            if (sb.value() == k_sb and self._current_book_id() == k_cur
                    and any(b.id == k_id for b in self._book_model._filtered)):
                return (at_top, k_id, k_y)
            self._kept_anchor = None
        if idx is None or not idx.isValid():
            cur = view.currentIndex()
            if cur.isValid() and view.visualRect(cur).intersects(view.viewport().rect()):
                idx = cur
        if idx is None or not idx.isValid():
            first = self._first_visible_row()
            idx = self._book_model.index(first, 0) if first is not None else None
        if idx is None or not idx.isValid():
            return (at_top, None, 0)
        return (at_top, idx.data(ROLE_BOOK).id, view.visualRect(idx).top())

    def _restore_anchor(self, anchor) -> None:
        at_top, book_id, y = anchor
        view = self._list_view
        sb = view.verticalScrollBar()
        view.doItemsLayout()               # the scrollbar's new range, before setValue
        if at_top:
            sb.setValue(sb.minimum())
            return
        if book_id is None:
            return
        for row, b in enumerate(self._book_model._filtered):
            if b.id == book_id:
                sb.setValue(sb.value() + view.visualRect(self._book_model.index(row, 0)).top() - y)
                return

    def _visible_rows(self) -> dict:
        """{book id: (x, y)} for the rows on screen: to tell whether a pass moved any."""
        first = self._first_visible_row()
        if first is None:
            return {}
        view = self._list_view
        bottom = view.viewport().rect().bottom()
        out = {}
        for row in range(first, self._book_model.rowCount()):
            r = view.visualRect(self._book_model.index(row, 0))
            if r.top() > bottom:
                break
            out[self._book_model._filtered[row].id] = (r.x(), r.y())
        return out

    def _apply_pending_changes(self) -> None:
        paths, reread = self._pending_paths, self._pending_reread
        self._pending_paths, self._pending_reread = set(), set()
        self._pending_poll.stop()
        t0 = time.perf_counter()
        model, view = self._book_model, self._list_view
        sort_before = self.sort_combo.currentData()
        self._rebuild_sort_combo()
        if self.sort_combo.currentData() != sort_before:
            # The sort's own menu entry went (the last book with progress or a finish was
            # removed): the whole list changes, so one reset with the anchor put back.
            anchor = self._capture_anchor()
            self.refresh(force=True)
            self._restore_anchor(anchor)
            self._keep_anchor(anchor)
            self.last_row_update = {"kind": "sort-reset", "ms": (time.perf_counter() - t0) * 1000}
            return
        fetched = self.db.get_visible_books_by_paths(paths)
        for b in fetched:
            b.speed = self.config.get_book_speed(b.id) or 1.0
        fetched_ids = {b.id for b in fetched}
        fetched_paths = {b.path for b in fetched}
        removed = {b.id for b in model._books
                   if b.path in paths and b.path not in fetched_paths and b.id not in fetched_ids}
        known = {b.id for b in model._books}
        inserted = [b for b in fetched if b.id not in known]
        for b in fetched:
            shown = model.book_for_id(b.id)
            if shown is not None and shown.path != b.path:
                self._delegate.rename_path(shown.path, b.path)
        model.set_finished_dates(self.db.get_finished_book_data())
        anchor = self._capture_anchor()
        before = self._visible_rows()
        t_prep = time.perf_counter()
        view.setUpdatesEnabled(False)
        try:
            kind = model.apply_book_changes(fetched, removed)
            model.emit_for_ids(fetched_ids)
            t_model = time.perf_counter()
            self._restore_anchor(anchor)
        finally:
            view.setUpdatesEnabled(True)
        self._keep_anchor(anchor)
        t_end = time.perf_counter()
        t_pass = (t_end - t0) * 1000
        stages = {"prep": round((t_prep - t0) * 1000, 1),
                  "model": round((t_model - t_prep) * 1000, 1),
                  "layout": round((t_end - t_model) * 1000, 1)}
        self._refresh_search_match_state()
        if self._visible_rows() != before:
            self._click_block_until = time.monotonic() + self._CLICK_BLOCK_S
        self._fix_states_after_rows_changed()
        # A re-read book's new cover arrives through reload_covers_in_place (the scanner's
        # covers_changed), open Library or closed.
        if inserted and getattr(self, '_preload_queue', None):
            self._preload_queue.extend(inserted)
        QTimer.singleShot(0, self._load_visible_covers)
        self.last_row_update = {"kind": kind, "ms": t_pass, "inserted": len(inserted),
                                "removed": len(removed), "fetched": len(fetched), **stages}
        logger.warning(f"[LIBRARY-ROWS] {kind}: +{len(inserted)} -{len(removed)} "
                       f"fetched={len(fetched)} in {t_pass:.1f}ms {stages}")

    def _fix_states_after_rows_changed(self) -> None:
        """A removed book can't keep the keyboard highlight or the hover: they move to the
        current row's book (which Qt moved to the next row), or clear."""
        model, d = self._book_model, self._delegate
        shown_paths = {b.path for b in model._filtered}
        shown_ids = {b.id for b in model._filtered}
        cur = self._list_view.currentIndex()
        cur_book = cur.data(ROLE_BOOK) if cur.isValid() else None
        if d._kbd_selected_path is not None and d._kbd_selected_path not in shown_paths:
            d._kbd_selected_path = cur_book.path if cur_book else None
        if d._kbd_hover_path is not None and d._kbd_hover_path not in shown_paths:
            d._kbd_hover_path = cur_book.path if cur_book else None
        if model._hovered_path is not None and model._hovered_path not in shown_ids:
            model.set_hovered(None)

    def reload_covers_in_place(self, paths) -> None:
        """These books' covers changed on disk (a re-read wrote a new thumbnail, or a relink
        moved the cover): reload each cached picture in place, Library open or closed, with
        no placeholder in between. A few per tick (PRELOAD_BATCH_SIZE), as the preloader."""
        for path in paths:
            if path not in self._cover_reload_queue:
                self._cover_reload_queue.append(path)
        if self._cover_reload_queue and not self._cover_reload_timer.isActive():
            self._cover_reload_timer.start()

    def _drain_cover_reloads(self) -> None:
        if getattr(self, '_is_animating', False):
            return
        for _ in range(PRELOAD_BATCH_SIZE):
            if not self._cover_reload_queue:
                self._cover_reload_timer.stop()
                return
            book = self.db.get_book(self._cover_reload_queue.pop(0)) if self.db else None
            if book is None:
                continue
            if book.id in _cover_cache or self._delegate.has_sized_cover(book.id):
                self._reload_cover_in_place(book)
        if not self._cover_reload_queue:
            self._cover_reload_timer.stop()

    def _reload_cover_in_place(self, book) -> None:
        """A re-read may have written a new thumbnail at the same path: load it again, but
        keep showing the old one until the new one arrives (no placeholder flash); the sized
        copies go when it does (_on_cover_loaded)."""
        self._evict_sized_on_load.add(book.id)
        self._trigger_cover_load(book)

    def _apply_current_sort_filter(self):
        text = self.search_field.text().lower().strip()
        self._book_model.filter_books(text)

        sort_key  = self.sort_combo.currentData()
        ascending = getattr(self, '_sort_ascending', True)
        direction = "ascending" if ascending else "descending"
        self._book_model.sort_books(SORT_KEY_MAP.get(sort_key, "title"), direction)
        self.config.set_library_sort_key(sort_key)
        self.config.set_library_sort_ascending(ascending)

    # ── Cover loading ────────────────────────────────────────────────────────

    def _first_visible_row(self) -> Optional[int]:
        """Row index of the topmost visible book via a visualRect binary search — the true
        first-visible row (indexAt(topLeft) is unreliable in IconMode because it can land in
        an inter-cell gutter). Returns None if the layout isn't ready (item 0 has no rect) or
        there are no rows. Single source of "what's on top" — used by both _load_visible_covers
        and the view-mode-switch position capture, which must agree."""
        row_count = self._book_model.rowCount()
        if row_count == 0:
            return None
        first_idx = self._book_model.index(0, 0)
        if not first_idx.isValid() or self._list_view.visualRect(first_idx).isEmpty():
            return None
        viewport_rect = self._list_view.viewport().rect()
        def _vr(row): return self._list_view.visualRect(self._book_model.index(row, 0))
        lo, hi = 0, row_count - 1
        while lo < hi:
            mid = (lo + hi) // 2
            if _vr(mid).bottom() < viewport_rect.top():
                lo = mid + 1
            else:
                hi = mid
        return lo

    def _rows_to_cover(self) -> Optional[tuple]:
        """(first, last) row whose cover has to be there: the visible ones and 5 on each side.
        None if the panel is hidden or not laid out yet."""
        if not self.isVisible():
            return None
        first_row = self._first_visible_row()
        if first_row is None:  # layout not ready
            return None
        # Use visualRect to find the true visible row range — indexAt(bottomRight)
        # is unreliable in IconMode (grid) because it lands in inter-cell gutters.
        viewport_rect = self._list_view.viewport().rect()
        row_count = self._book_model.rowCount()
        def _vr(row): return self._list_view.visualRect(self._book_model.index(row, 0))
        lo, hi = first_row, row_count - 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if _vr(mid).top() > viewport_rect.bottom():
                hi = mid - 1
            else:
                lo = mid
        return max(0, first_row - 5), min(row_count - 1, lo + 5)

    def _ids_on_screen(self) -> list:
        """Books whose covers the memory limit must not drop (see cover_memory.py)."""
        rows = self._rows_to_cover()
        return [b.id for b in self._book_model._filtered[rows[0]:rows[1] + 1]] if rows else []

    def _load_visible_covers(self):
        self._last_scrolled = time.monotonic()
        rows = self._rows_to_cover()
        if rows is None:
            return
        first_row, last_row = rows
        in_flight = {getattr(w, '_book_id', None) for w in self._active_workers}
        dispatched = 0
        skipped_cached = 0
        skipped_flight = 0
        for row in range(first_row, last_row + 1):
            index = self._book_model.index(row, 0)
            book  = index.data(ROLE_BOOK)
            if not book:
                continue
            if COVERS.for_library(book.id):
                skipped_cached += 1
                continue
            if book.id in in_flight:
                skipped_flight += 1
                continue
            self._trigger_cover_load(book)
            dispatched += 1
        import time as _time
        logger.debug(f"[STUTTER-TRACE] t={_time.perf_counter():.6f} _load_visible_covers: "
                     f"rows={first_row}-{last_row} dispatched={dispatched} "
                     f"skipped_cached={skipped_cached} skipped_flight={skipped_flight}")

    def _trigger_cover_load(self, book):
        from .cover_loader import CoverLoaderWorker
        active_path = self.db.get_active_cover_path(book.path) if self.db else None
        worker = CoverLoaderWorker(book, active_cover_path=active_path)
        worker._book_id = book.id
        self._active_workers.add(worker)
        worker.signals.cover_loaded.connect(self._on_cover_loaded, Qt.ConnectionType.QueuedConnection)
        worker.signals.finished.connect(lambda w=worker: self._active_workers.discard(w), Qt.ConnectionType.QueuedConnection)
        QThreadPool.globalInstance().start(worker)

    def _on_cover_loaded(self, book_id, image):
        import time as _time
        logger.debug(f"[STUTTER-TRACE] t={_time.perf_counter():.6f} _on_cover_loaded: "
                     f"book_id={book_id} is_animating={getattr(self, '_is_animating', False)}")
        if image.isNull():
            return
        if image.width() > 320 or image.height() > 480:
            image = image.scaled(
                320, 480,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        pixmap = QPixmap.fromImage(image)
        dpr = self.screen().devicePixelRatio() if self.screen() else 1.0
        pixmap.setDevicePixelRatio(dpr)
        _cover_cache[book_id] = pixmap  # write to cache directly
        if book_id in self._evict_sized_on_load:
            self._evict_sized_on_load.discard(book_id)
            self._delegate.evict_sized_cover(book_id)
            path = next((b.path for b in self._book_model._books if b.id == book_id), "")
            self.cover_reloaded.emit(book_id, path)
        if not getattr(self, '_is_animating', False):
            self._book_model.notify_cover_cached(book_id)  # emit dataChanged only if not sliding

    def refresh_book_cover(self, book_path: str) -> None:
        """Evict stale cache entry and reload cover for a single book by path."""
        book = self.db.get_book(book_path)
        if book is None:
            return
        _cover_cache.pop(book.id, None)
        self._delegate.evict_sized_cover(book.id)
        self._trigger_cover_load(book)

    # ── Sort / filter ────────────────────────────────────────────────────────

    def _toggle_sort_direction(self):
        self._sort_ascending = not getattr(self, '_sort_ascending', True)
        self.sort_dir_btn.setText("↑" if self._sort_ascending else "↓")
        sort_key  = self.sort_combo.currentData()
        direction = "ascending" if self._sort_ascending else "descending"
        self._book_model.sort_books(SORT_KEY_MAP.get(sort_key, "title"), direction)
        self.config.set_library_sort_ascending(self._sort_ascending)
        QTimer.singleShot(0, self._load_visible_covers)

    def _on_sort_changed(self):
        sort_key = self.sort_combo.currentData()
        self._sort_ascending = self.__class__._SORT_DIRECTION_DEFAULTS.get(sort_key, True)
        self.sort_dir_btn.setText("↑" if self._sort_ascending else "↓")
        direction = "ascending" if self._sort_ascending else "descending"
        self._book_model.sort_books(SORT_KEY_MAP.get(sort_key, "title"), direction)
        self.config.set_library_sort_key(sort_key)
        self.config.set_library_sort_ascending(self._sort_ascending)
        self._last_filter_mode = sort_key
        self._refresh_search_match_state()
        QTimer.singleShot(0, self._load_visible_covers)

    def _apply_sort_shortcut(self, key) -> None:
        """Keyboard sort-field shortcut decision (see _SORT_KEY_SHORTCUTS). Three outcomes,
        all reusing existing mouse-path handlers — no duplicated sort logic:
          field absent from the current dropdown (conditional Progress/Finished) → no-op;
          field already active                                                   → toggle
            direction via _toggle_sort_direction (the exact asc/desc arrow-button path);
          otherwise                                                              → select the
            field via setCurrentIndex, whose currentTextChanged fires _on_sort_changed and
            applies the field's fixed fresh-selection default direction.
        Split out of _list_key's closure so the branch decision is unit-testable against a
        fake combo (tests/test_library_shortcuts.py)."""
        target = self._SORT_KEY_SHORTCUTS[key]
        idx = self.sort_combo.findData(target)
        if idx == -1:
            return  # Progress/Finished not present for this library → silent no-op
        if self.sort_combo.currentData() == target:
            self._toggle_sort_direction()
        else:
            self.sort_combo.setCurrentIndex(idx)

    def _apply_view_mode_shortcut(self, key) -> None:
        """Keyboard view-mode shortcut decision (see _VIEW_MODE_SHORTCUTS). Selecting the
        already-active mode is an explicit no-op (setCurrentIndex on the current index wouldn't
        fire currentTextChanged anyway, but the guard makes the no re-layout/re-animation
        guarantee unmistakable); otherwise setCurrentIndex fires _on_view_mode_changed (the
        mouse path). Split out for the same unit-testability reason as _apply_sort_shortcut."""
        target_idx = self._VIEW_MODE_SHORTCUTS[key]
        if self.style_combo.currentIndex() != target_idx:
            self.style_combo.setCurrentIndex(target_idx)

    def _measure_list_field_elision(self, index, book) -> tuple[bool, bool]:
        """(title_elided, author_elided) for `book` at `index`, read via BookDelegate.
        _list_author_layout's own output (disp_title != title / disp_author != author — the
        SAME elision computation mouse hover already uses; no new text-width measurement).
        Shared by _apply_list_expand_shortcut and _flash_keyboard_selection_list's initial-
        state assignment so both use one measurement path."""
        opt = QStyleOptionViewItem()
        self._delegate.initStyleOption(opt, index)
        opt.rect = self._list_view.visualRect(index)
        # hovered=False: the real mouse-hover state is irrelevant here — this call exists only
        # to read title_elided/author_elided via the returned disp_* strings.
        lay = self._delegate._list_author_layout(opt, book, self._delegate._hover_pos, False)
        return (lay.disp_title != lay.title, lay.disp_author != lay.author)

    def _apply_list_expand_shortcut(self, key) -> None:
        """List-mode keyboard title/author expand (Left/Right on the keyboard-selected row).
        Delegates the actual state transition to the pure _next_list_expand_field helper
        (unit-tested in tests/test_library_shortcuts.py without needing a live paint).
        Triggers a targeted repaint so the change is visible immediately — this is pure
        paint-state, no model dataChanged needed (nothing else about the row changed)."""
        idx = self._list_view.currentIndex()
        book = idx.data(ROLE_BOOK) if idx.isValid() else None
        if not book:
            return
        title_elided, author_elided = self._measure_list_field_elision(idx, book)
        current_field = (self._delegate._kbd_expand_field
                          if self._delegate._kbd_expand_path == book.path else None)
        next_field = _next_list_expand_field(key, current_field, title_elided, author_elided)
        if next_field == current_field:
            return  # no-op (already there, or short-field guard)
        self._delegate._kbd_expand_path = book.path if next_field else None
        self._delegate._kbd_expand_field = next_field
        self._list_view.viewport().update()

    def _refresh_search_match_state(self):
        no_match = self._book_model.filter_empty
        incomplete = _is_incomplete_year_filter(self.search_field.text().lower().strip())
        if no_match and not incomplete:
            # get_committed_theme(), not get_current_theme() — typing in the
            # search field is an ordinary UI event unrelated to a theme
            # change, and Library is invisible during any hover. See
            # _resolve_theme_colors's matching comment and
            # review/Design_260804_write_path_confinement.md.
            main_win = self.parent()
            tm = getattr(main_win, 'theme_manager', None)
            if tm:
                from ..themes import _resolve_theme
                theme = _resolve_theme(tm.get_committed_theme())
            else:
                theme = {}
            text_color = theme.get('search_error_text', '#ffaaaa')
            self.search_field.setStyleSheet(
                f"background-color: rgba(120, 0, 0, 0.6); color: {text_color};"
            )
        else:
            self.search_field.setStyleSheet("")

    def _on_search_changed(self, text):
        if not self._programmatic_search_update:
            # A real user edit (typing, or QLineEdit.clear() from right-click/Escape) — this IS
            # the user's explicit filter text now, not a click-filter override.
            self._explicit_filter_text = text
        self._book_model.filter_books(text.lower().strip())
        self._refresh_search_match_state()
        QTimer.singleShot(0, self._load_visible_covers)

    @staticmethod
    def _classify_filter(text: str):
        """Returns 'tag', 'year', or 'text' for a non-empty search string.

        Drives which of the three "Persist search filter" toggles governs this string. Must
        recognise every year form _apply_filter_and_sort does, or a year filter gets persisted
        under the user's *text* preference: '=1984' and negative years were both misfiled as
        'text' before 2026-07-30.

        '@author' is deliberately 'text' — it is a text search, just field-scoped, so the text
        toggle is the right one to govern it.
        """
        if text.startswith('#'):
            return 'tag'
        if _parse_year_range(text) is not None or _parse_exact_year(text) is not None:
            return 'year'
        if text[:1] in '<>' and _is_year_number(text[1:]):
            return 'year'
        return 'text'

    def save_search_filter(self):
        """Persist the current search field text to config on app close."""
        if not self.config.get_persist_filter_enabled():
            return
        text = self._explicit_filter_text
        if not text:
            self.config.settings.setValue("persisted_filter", "")
            return
        kind = self._classify_filter(text)
        allowed = (
            (kind == 'tag' and self.config.get_persist_filter_tag()) or
            (kind == 'year' and self.config.get_persist_filter_year()) or
            (kind == 'text' and self.config.get_persist_filter_text())
        )
        self.config.settings.setValue("persisted_filter", text if allowed else "")

    # ── Live progress ────────────────────────────────────────────────────────

    def update_current_book_progress(self):
        if getattr(self, '_is_animating', False):
            return
        if not self.player_instance:
            return

        pos = self.player_instance.time_pos or 0.0
        dur = self.player_instance.duration  or 0.0

        book = getattr(self.window(), '_current_book', None)
        if not book or dur <= 0:
            return

        self._book_model.update_playing_progress(book.id, pos, dur)

    def on_book_relinked(self, book_id: int) -> None:
        """Give the model the relinked book's new path and cover path at once (see
        BookModel.update_book_location). The lists' full refresh follows after the scan."""
        book = self.db.get_book_by_id(book_id) if self.db else None
        if book is not None:
            shown = self._book_model.book_for_id(book_id)
            if shown is not None:
                self._delegate.rename_path(shown.path, book.path)
            self._book_model.update_book_location(book_id, book.path, book.cover_path)

    def set_playing_path(self, path: str) -> None:
        self._delegate.set_playing_path(path)
        # Sync playing ID to the model to avoid window traversals
        self._book_model._playing_id = self._book_model._id_for_path(path)
        self._list_view.viewport().update()

    def set_is_playing(self, playing: bool) -> None:
        self._delegate.set_is_playing(playing)
        self._list_view.viewport().update()

    def set_hover_fade_enabled(self, mode: str) -> None:
        self._delegate.set_hover_fade_enabled(mode)

    def set_search(self, text: str) -> None:
        # Guard so _on_search_changed can tell this click-originated change apart from a real
        # user edit — only real edits update _explicit_filter_text.
        self._programmatic_search_update = True
        self.search_field.setText(text)
        self._programmatic_search_update = False
        self._tag_filter_active = True

    def clear_tag_filter_if_active(self) -> None:
        """Called every time the library opens (fresh manual open, or as the first step of
        applying a NEW click-filter — see _open_library_flow/_on_tag_filter_requested). Reverts
        a currently-active click-filter (tag OR author/narrator/year) back to the user's last
        explicitly-set text, same as the field-click toggle-off — NOT to "". Without this, any
        path that reopens the library while a click-filter is showing (including chaining a
        second tag click) would silently overwrite the user's real typed/searched text instead
        of restoring it.

        Uses the same programmatic guard as set_search: this is housekeeping, not a genuine
        user edit, and setText() must not be read as one by _on_search_changed — else it would
        overwrite _explicit_filter_text with whatever this call sets, instead of leaving it
        untouched."""
        if self._tag_filter_active:
            self._programmatic_search_update = True
            self.search_field.setText(self._explicit_filter_text)
            self._programmatic_search_update = False
            self._tag_filter_active = False

    # ── Hide ─────────────────────────────────────────────────────────────────

    def _rotate_view_mode_labels(self):
        self.style_combo.blockSignals(True)
        for i, (_, options) in enumerate(VIEW_MODES):
            self.style_combo.setItemText(i, random.choice(options))
        self.style_combo.blockSignals(False)

    # ── Idle preload ─────────────────────────────────────────────────────────

    def _current_sized_key_dims(self) -> Optional[tuple]:
        """Device-pixel (dev_w, dev_h) the preloader should warm _sized_cover_cache to for
        the CURRENT view mode — the exact key _get_sized_cover computes at paint time
        (round(target * dpr)). Returns None when the mode draws no scaled cover (List), or
        when the panel has no screen yet. DPR is read here, on the MAIN thread, and passed
        by value into the worker — the worker must never read screen()/DPR itself."""
        cell = self._delegate.cover_cell_size()
        if cell is None:
            return None
        screen = self.screen()
        dpr = screen.devicePixelRatio() if screen else 1.0
        dev_w = max(1, round(cell[0] * dpr))
        dev_h = max(1, round(cell[1] * dpr))
        return (dev_w, dev_h)

    def _preload_paused(self) -> bool:
        """Per-batch gate: True while it is unsafe to run background preload work.
        Pauses ONLY during active animations + scan/theme-flow (the confirmed-to-interfere
        states); NOT gated on a static open panel, the Stats Month tab, playback, or seeking
        (all tested safe). Playback/seeking are deliberately allowed."""
        mw = self.window()
        # Scan in progress
        scanner = getattr(mw, 'scanner', None)
        if scanner is not None and scanner.is_running():
            return True
        return self._ui_busy()

    def _ui_busy(self) -> bool:
        """A theme fade, a flow animation on either slider, or a panel slide is running: the
        animation half of _preload_paused, without its scan check. The launch small scan
        waits on this before starting (folder-watch spec 5.2), since it IS a scan."""
        mw = self.window()
        tm = getattr(mw, 'theme_manager', None)
        if tm is not None:
            # Theme fade in flight
            if getattr(tm, '_fade_in_flight', False):
                return True
            fade_anim = getattr(tm, '_fade_anim', None)
            if fade_anim is not None and fade_anim.state() == QPropertyAnimation.State.Running:
                return True
        # Cover-art / book-switch flow animation (either slider)
        for slider_attr in ('progress_slider', 'chapter_progress_slider'):
            slider = getattr(mw, slider_attr, None)
            flow = getattr(slider, '_flow_anim', None) if slider is not None else None
            if flow is not None and flow.state() == QPropertyAnimation.State.Running:
                return True
        # Any panel slide animation running
        pm = getattr(mw, 'panel_manager', None)
        if pm is not None and pm.is_any_panel_animating():
            return True
        return False

    def start_idle_preload(self):
        if getattr(self, '_preload_timer', None) and self._preload_timer.isActive():
            return  # already running

        # Resume interrupted queue, or build a fresh one. A book stays queued if it needs
        # EITHER its raw cover (_cover_cache) OR its current-view-mode sized entry
        # (_sized_cover_cache) — the whole point of this pass is that a raw-warm-but-
        # sized-cold book (viewed once, or warmed by an earlier raw-only preload) still
        # needs sized warming. The per-tick skip re-checks this, so an already-fully-warm
        # book is dropped cheaply.
        if not getattr(self, '_preload_queue', None):
            sort_key  = SORT_KEY_MAP.get(self.config.get_library_sort_key(), "title")
            if sort_key not in self.db._ALLOWED_SORT_COLUMNS:
                sort_key = "title"
            ascending = self.config.get_library_sort_ascending()
            books = self.db.get_all_books(sort_by=sort_key, order="ASC" if ascending else "DESC")
            # Stats' Day/Week/Month tabs show whatever had listening activity in a
            # period, which can include books later excluded/soft-deleted/missing —
            # get_all_books()'s active-library filter means those covers would
            # otherwise NEVER preload no matter how long the app idles (confirmed
            # live 2026-08-08: 21 of 70 distinct books in real Stats history fell
            # into this gap). Appended, not interleaved — history-only books have
            # no natural library sort position and are lower priority than the
            # visible library. get_stats_history_only_books() is a cheap indexed
            # query (measured sub-ms), safe to call every queue rebuild.
            history_only = self.db.get_stats_history_only_books()
            books = list(books) + history_only
            room = COVERS.room_for(len(books))
            if room < len(books):
                # Not all of them fit in memory: what is around the list's position.
                shown, at = self._book_model._filtered, self._first_visible_row() or 0
                near = sorted(range(len(shown)), key=lambda row: abs(row - at))
                books = [shown[row] for row in near[:max(0, room - len(history_only))]] + history_only
            self._preload_queue = [b for b in books if self._needs_preload(b.id)]

        if not self._preload_queue:
            return

        if not getattr(self, '_preload_timer', None):
            self._preload_timer = QTimer(self)
            self._preload_timer.setSingleShot(False)
            self._preload_timer.timeout.connect(self._preload_tick)
        self._preload_timer.setInterval(PRELOAD_INTERVAL_MS)
        self._preload_timer.start()

    def _needs_preload(self, book_id: int) -> bool:
        """A book needs a preload pass if its raw cover is not cached, OR (for the current
        view mode) its sized entry is not cached. Sized target None (e.g. List mode) means
        only the raw cover matters."""
        if COVERS.for_library(book_id) is None:
            return True
        target = self._current_sized_key_dims()
        if target is None:
            return False
        return (book_id, target[0], target[1]) not in self._delegate._sized_cover_cache

    def _preload_tick(self):
        if not getattr(self, '_preload_queue', None):
            self._preload_timer.stop()
            return
        # Per-batch gate: pause (leave the queue intact) during interfering states. The
        # 5s idle-restart machinery in MainWindow.eventFilter resumes us after inactivity;
        # here we simply skip this tick and try again on the next one.
        if self._preload_paused():
            return
        from .cover_loader import CoverLoaderWorker
        sized_target = self._current_sized_key_dims()
        for _ in range(PRELOAD_BATCH_SIZE):
            if not self._preload_queue:
                break
            book = self._preload_queue.pop(0)
            # Look the book up by id: a relink since the queue was built changed its path
            # and cover path, and the old thumbnail is gone (spec 5.3, plan item 3).
            book = self._book_model.book_for_id(book.id) or book
            raw_needed = COVERS.for_library(book.id) is None
            sized_needed = (
                sized_target is not None
                and (book.id, sized_target[0], sized_target[1]) not in self._delegate._sized_cover_cache
            )
            if not raw_needed and not sized_needed:
                continue
            active_path = self.db.get_active_cover_path(book.path) if self.db else None
            worker = CoverLoaderWorker(
                book,
                active_cover_path=active_path,
                sized_target=sized_target if sized_needed else None,
            )
            worker._book_id = book.id
            # cover_loaded warms _cover_cache; sized_cover_loaded warms _sized_cover_cache.
            # Both are QueuedConnection so the QImage->QPixmap conversion + dict write run on
            # the main thread (never write either cache from the worker).
            worker.signals.cover_loaded.connect(self._on_preload_cover_loaded, Qt.ConnectionType.QueuedConnection)
            worker.signals.sized_cover_loaded.connect(self._on_preload_sized_cover_loaded, Qt.ConnectionType.QueuedConnection)
            QThreadPool.globalInstance().start(worker)
            self._active_workers.add(worker)
            worker.signals.finished.connect(
                lambda w=worker: self._active_workers.discard(w),
                Qt.ConnectionType.QueuedConnection
            )

    def _on_preload_cover_loaded(self, book_id, image):
        if image.isNull():
            return
        pixmap = QPixmap.fromImage(image)
        dpr = self.screen().devicePixelRatio() if self.screen() else 1.0
        pixmap.setDevicePixelRatio(dpr)
        _cover_cache[book_id] = pixmap
        # If the model is showing this book, notify it
        if not getattr(self, '_is_animating', False):
            self._book_model.notify_cover_cached(book_id)

    def _on_preload_sized_cover_loaded(self, book_id, dev_w, dev_h, image):
        """Main-thread tail of the sized-warming path: convert the off-thread-scaled QImage
        to a QPixmap and store it under the exact key _get_sized_cover uses at paint time.
        Keying MUST match _get_sized_cover: (book_id, dev_w, dev_h) with dev_* already
        computed as round(target * dpr) on the main thread at enqueue time, and DPR set on
        the pixmap so its own devicePixelRatio matches what the paint path expects."""
        if image.isNull():
            return
        pixmap = QPixmap.fromImage(image)
        dpr = self.screen().devicePixelRatio() if self.screen() else 1.0
        pixmap.setDevicePixelRatio(dpr)
        self._delegate._sized_cover_cache[(book_id, dev_w, dev_h)] = pixmap
        if not getattr(self, '_is_animating', False):
            self._book_model.notify_cover_cached(book_id)

    def cancel_preload(self):
        if getattr(self, '_preload_timer', None) and self._preload_timer.isActive():
            self._preload_timer.stop()
            # leave _preload_queue intact so start_idle_preload can resume
        self._active_workers.clear()

    def preload_complete(self) -> bool:
        return not getattr(self, '_preload_queue', None)

    def showEvent(self, event):
        super().showEvent(event)
        if self._book_model.filter_empty:
            self.search_field.blockSignals(True)
            self.search_field.clear()
            self.search_field.setStyleSheet("")
            self.search_field.blockSignals(False)
            self._book_model.filter_books("")
        QTimer.singleShot(0, self._load_visible_covers)
        self._progress_timer.start()
        # Give the list keyboard focus immediately so arrow keys navigate without the user
        # having to click or Tab into anything first.
        self._list_view.setFocus()
        # Square mode's row-alignment fix (_apply_view_mode) reads _list_view.viewport().height()
        # to compute the correct top margin — but the FIRST call (from _setup_ui, at construction
        # time) runs before the panel has ever actually been laid out, so it can read a wrong
        # (too-large) viewport height and apply an oversized margin. Confirmed live, 2026-07-10:
        # the panel opened with a visibly huge top gutter that only "settled" to the correct
        # value once a manual view-mode switch re-ran the same computation after real layout had
        # happened. Re-running it here, deferred one event-loop tick (same idiom as
        # _load_visible_covers above) so Show has fully completed first, fixes the first-open
        # case without needing the user to touch the mode selector.
        def _reapply_view_mode_after_layout_settles():
            self._apply_view_mode(self._delegate._view_mode)
            self._first_show_geometry_settled = True
        QTimer.singleShot(0, _reapply_view_mode_after_layout_settles)

    def hideEvent(self, event):
        self._pointer_in_list = False
        self._progress_timer.stop()
        super().hideEvent(event)
        self._book_model.set_hovered(None)
        self._rotate_view_mode_labels()

    def evict_cover(self, book_id: int) -> None:
        _cover_cache.pop(book_id, None)
        self._delegate.evict_sized_cover(book_id)

    def get_cached_cover(self, book_id: int):
        return _cover_cache.get(book_id)        # the full picture or nothing: the player shows it large

    def at_rest(self) -> bool:
        """Nothing moves or fades in the list: no scroll for a second, no highlight or hover
        fade, no scrolling title. Freed memory may be given back while this is so."""
        delegate = self._delegate
        target = delegate._list_hover_bg_color.alpha()
        return (time.monotonic() - self._last_scrolled > 1
                and not delegate._scroll_timer.isActive()
                and all(path == delegate._list_hovered_path and alpha >= target
                        for path, alpha in delegate._hover_fade.items())
                and not any(a is not None and a.state() == QVariantAnimation.State.Running
                            for a in (self._kbd_fade_anim, self._kbd_quick_fade_anim)))


ROLE_BOOK     = Qt.UserRole + 0
ROLE_COVER    = Qt.UserRole + 1
ROLE_HOVERED  = Qt.UserRole + 2
ROLE_SHOW_REM = Qt.UserRole + 3
ROLE_LIVE_POS = Qt.UserRole + 4
ROLE_LIVE_DUR = Qt.UserRole + 5


class BookModel(QAbstractListModel):

    def __init__(self, db=None, parent=None):
        super().__init__(parent)
        self._db = db
        self._books: list[Book] = []
        self._filtered: list[Book] = []
        self._covers = _cover_cache  # shared singleton — preloader writes here before model exists
        self._show_remaining: dict[str, bool] = {}
        self._live_pos: dict[str, float] = {}
        self._live_dur: dict[str, float] = {}
        self._playing_id: Optional[int] = None
        self._hovered_path: Optional[str] = None
        self._filter_text: str = ""
        self._sort_field: str = "title"
        self._sort_direction: str = "ascending"
        self.filter_empty: bool = False
        self._filter_no_match: bool = False
        self._finished_dates: dict[int, object] = {}

    # ── QAbstractListModel interface ────────────────────────────────────────

    def rowCount(self, parent=QModelIndex()) -> int:
        return len(self._filtered)

    def data(self, index: QModelIndex, role: int = Qt.DisplayRole):
        if not index.isValid() or not (0 <= index.row() < len(self._filtered)):
            return None
        book = self._filtered[index.row()]

        if role == ROLE_BOOK:
            return book
        if role == ROLE_COVER:
            return COVERS.for_library(book.id)
        if role == ROLE_HOVERED:
            return self._hovered_path == book.id
        if role == ROLE_SHOW_REM:
            return self._show_remaining.get(book.id, True)
        if role == ROLE_LIVE_POS:
            return self._live_pos.get(book.id, book.progress or 0.0)
        if role == ROLE_LIVE_DUR:
            return self._live_dur.get(book.id, book.duration or 0.0)
        if role == Qt.DisplayRole:
            return book.title
        return None

    # ── Data mutation ───────────────────────────────────────────────────────

    def set_books(self, books: list[Book]) -> None:
        self.beginResetModel()
        try:                                   # see filter_books for why this is guarded
            self._books = list(books)

            # Retain live position only for the currently playing book
            self._live_pos = {k: v for k, v in self._live_pos.items() if k == self._playing_id}
            self._live_dur = {k: v for k, v in self._live_dur.items() if k == self._playing_id}

            self._apply_filter_and_sort()
        finally:
            self.endResetModel()

    def set_finished_dates(self, dates: dict) -> None:
        self._finished_dates = dates

    def update_book_metadata(self, book_id: int, title: str, author: str, narrator: str = "", year: object = None) -> None:
        for book in self._books:
            if book.id == book_id:
                book.title = title
                book.author = author
                book.narrator = narrator or None
                book.year = year
                break
        # Re-sort with row signals: this used to call _apply_filter_and_sort with none, so
        # after a title edit the view's rows and the model's rows disagreed until the next
        # reset (2026-12-23, the same update code as a scan's row-by-row changes).
        self.sync_filtered()
        self._emit_for_id(book_id)

    def update_book_location(self, book_id: int, path: str, cover_path) -> None:
        """A relink moved this book's row to a new folder: update its path and cover path in
        place and repaint its row, without a model reset (spec 2026-11-18 section 4.1). Until
        the post-scan refresh, a cover load used the old path, found no active cover there and
        fell back to the old thumbnail, which the relink had deleted: no cover (2026-12-23)."""
        for books in (self._books, self._filtered):
            for book in books:
                if book.id == book_id:
                    book.path = path
                    book.cover_path = cover_path
        self._emit_for_id(book_id)

    def update_cover(self, book_id: int, pixmap: QPixmap) -> None:
        self._covers[book_id] = pixmap
        self._emit_for_id(book_id)

    def notify_cover_cached(self, book_id: int) -> None:
        self._emit_for_id(book_id)

    def update_playing_progress(self, book_id: int, position: float, duration: float) -> None:
        self._playing_id = book_id
        self._live_pos[book_id] = position if position > MIN_PROGRESS else 0.0
        self._live_dur[book_id] = duration
        self._emit_for_id(book_id)

    def toggle_show_remaining(self, book_id: int) -> None:
        self._show_remaining[book_id] = not self._show_remaining.get(book_id, True)
        self._emit_for_id(book_id)

    def set_hovered(self, book_id: Optional[int]) -> None:
        previous = self._hovered_path
        self._hovered_path = book_id
        if previous is not None:
            self._emit_for_id(previous)
        if book_id is not None:
            self._emit_for_id(book_id)

    def apply_book_changes(self, upserts: list, removed_ids) -> str:
        """A scan changed some books while the Library is open (folder-watch spec 5.3).
        ``upserts``: visible books, fresh from the DB, added or replacing the row with the
        same id; ``removed_ids``: books no longer visible. Updates ``_books``, then shows the
        difference through sync_filtered: "rows", "reset" or "none"."""
        removed = set(removed_ids)
        fresh = {b.id: b for b in upserts}
        books = []
        for b in self._books:
            if b.id in removed:
                continue
            books.append(fresh.pop(b.id, b))
        books.extend(b for b in upserts if b.id in fresh)
        self._books = books
        return self.sync_filtered()

    def sync_filtered(self) -> str:
        """Recompute ``_filtered`` with the one rule (_apply_filter_and_sort) and tell the view
        only what differs, by book id, so the current row, the selection and the hover stay
        with their books (Pryme, 2026-12-23): remove runs, at most one reorder of the
        surviving books (layoutChanged with changePersistentIndexList), then insert runs.

        A search that had no match and now has one, or the reverse, swaps the whole list (a
        no-match search shows every book), so that case is one reset. Returns "rows",
        "reset" or "none"."""
        old = self._filtered
        old_no_match = self._filter_no_match
        try:
            self._apply_filter_and_sort()
        except Exception:
            self._filtered = old
            self._filter_no_match = old_no_match
            raise
        new = self._filtered
        self._filtered = old
        if self._filter_no_match != old_no_match:
            self.beginResetModel()
            try:
                self._filtered = new
            finally:
                self.endResetModel()
            return "reset"
        old_ids = [b.id for b in old]
        new_ids = [b.id for b in new]
        if old_ids == new_ids:
            self._filtered = new
            return "none"
        root = QModelIndex()
        keep = set(new_ids)
        # 1. Remove runs, bottom up, so earlier row numbers stay valid.
        row = len(old_ids) - 1
        while row >= 0:
            if old_ids[row] in keep:
                row -= 1
                continue
            last = row
            while row - 1 >= 0 and old_ids[row - 1] not in keep:
                row -= 1
            self.beginRemoveRows(root, row, last)
            try:
                del self._filtered[row:last + 1]
            finally:
                self.endRemoveRows()
            row -= 1
        # 2. One reorder of the survivors, if their order changed.
        present = {b.id for b in self._filtered}
        by_id = {b.id: b for b in new}
        survivors = [i for i in new_ids if i in present]
        current = [b.id for b in self._filtered]
        if survivors != current:
            self.layoutAboutToBeChanged.emit()
            try:
                new_row = {i: r for r, i in enumerate(survivors)}
                persistent = self.persistentIndexList()
                moved = []
                for idx in persistent:
                    r = idx.row()
                    if 0 <= r < len(current) and current[r] in new_row:
                        moved.append(self.index(new_row[current[r]], idx.column()))
                    else:
                        moved.append(QModelIndex())
                self._filtered = [by_id[i] for i in survivors]
                self.changePersistentIndexList(persistent, moved)
            finally:
                self.layoutChanged.emit()
        else:
            self._filtered = [by_id[i] for i in survivors]
        # 3. Insert runs, top down: before each run the list matches new up to its start.
        row = 0
        while row < len(new_ids):
            if new_ids[row] in present:
                row += 1
                continue
            first = row
            while row + 1 < len(new_ids) and new_ids[row + 1] not in present:
                row += 1
            self.beginInsertRows(root, first, row)
            try:
                self._filtered[first:first] = new[first:row + 1]
            finally:
                self.endInsertRows()
            row += 1
        self._filtered = new
        return "rows"

    def book_for_id(self, book_id):
        """The model's Book for an id, or None. The map is rebuilt whenever ``_books`` is
        replaced (set_books, apply_book_changes), so the preloader can call this per book."""
        if getattr(self, '_by_id_src', None) is not self._books:
            self._by_id = {b.id: b for b in self._books}
            self._by_id_src = self._books
        return self._by_id.get(book_id)

    # ── Sort / filter ───────────────────────────────────────────────────────

    def sort_books(self, field: str, direction: str) -> None:
        self._sort_field = field
        self._sort_direction = direction
        self.beginResetModel()
        try:                                   # see filter_books for why this is guarded
            self._apply_filter_and_sort()
        finally:
            self.endResetModel()

    def filter_books(self, text: str) -> None:
        self._filter_text = text.lower()
        self.beginResetModel()
        # try/finally so an exception in the filter can never strand the model between
        # begin/endResetModel. It stranded once for real: a book whose title had been emptied
        # from the Book Detail panel made the filter raise on None.lower(), so endResetModel()
        # never ran, and every later keystroke hit "beginResetModel called ... without calling
        # endResetModel first" — a broken model on top of the original error. Guarding the pair
        # is worth it regardless of that specific cause being fixed.
        try:
            self._apply_filter_and_sort()
        finally:
            self.endResetModel()
        # True if filter is active and produced no results (# alone is not a real filter)
        self.filter_empty = self._filter_no_match

    # ── Internal ────────────────────────────────────────────────────────────

    def _apply_filter_and_sort(self) -> None:
        # Narrow to the relevant subset for the current sort key first,
        # then apply text/tag/year filtering on that subset.
        from datetime import datetime as dt
        logger.debug(f"[STUTTER-TRACE] _apply_filter_and_sort: ENTRY "
                     f"len(self._books)={len(self._books)} filter_text={self._filter_text!r} "
                     f"sort_field={self._sort_field!r}")

        if self._sort_field == "last_played":
            source = [b for b in self._books if b.shows_progress]
        elif self._sort_field == "finished":
            source = [b for b in self._books if b.id in self._finished_dates]
        else:
            source = self._books

        text = self._filter_text
        if text:
            if text == '#':
                books = list(source)
                self._filter_no_match = False
            elif text.startswith('#'):
                tag = text[1:]
                if self._db:
                    tagged = self._db.get_paths_for_tag_prefix(tag)
                else:
                    tagged = set()
                matched = [b for b in source if b.path in tagged]
                self._filter_no_match = not matched
                books = matched if matched else list(source)
            # ── Year expressions ──────────────────────────────────────────────────────────
            # Order matters: the RANGE test must precede the bare-operator tests, because
            # '>2000<2010' would fail _is_year_number('2000<2010') and fall through to a text
            # search. Every year branch sets _filter_no_match = False — a year filter never
            # goes red; see _is_incomplete_year_filter for why.
            elif _parse_year_range(text) is not None:
                year_min, year_max = _parse_year_range(text)
                matched = [b for b in source
                           if b.year is not None and year_min <= b.year <= year_max]
                self._filter_no_match = False
                books = matched if matched else list(source)
            elif _parse_exact_year(text) is not None:
                year_exact = _parse_exact_year(text)
                matched = [b for b in source if b.year == year_exact]
                self._filter_no_match = False
                books = matched if matched else list(source)
            elif text.startswith('>') and _is_year_number(text[1:]):
                year_min = int(text[1:])
                matched = [b for b in source if b.year is not None and b.year >= year_min]
                self._filter_no_match = False
                books = matched if matched else list(source)
            elif text.startswith('<') and _is_year_number(text[1:]):
                year_max = int(text[1:])
                matched = [b for b in source if b.year is not None and b.year <= year_max]
                self._filter_no_match = False
                books = matched if matched else list(source)
            # ── Field-scoped text ─────────────────────────────────────────────────────────
            # Diacritic-aware matching here (and in the two branches below) via
            # _diacritic_aware_find/_startswith — asymmetric per character: a plain query
            # letter matches its accented field counterpart too, but an accented query
            # letter matches only that exact accent, never the plain base letter. Never
            # applied to `text` before this point, since the '#'/year syntax above must
            # stay diacritic-literal. See _diacritic_char_matches for the per-char rule.
            elif text.startswith('_'):
                # Title-starts-with match (title only). text is already lowercased upstream.
                prefix = text[1:]
                matched = [b for b in source
                           if _diacritic_aware_startswith(prefix, (b.title or "").lower())]
                self._filter_no_match = not matched
                books = matched if matched else list(source)
            elif text.startswith('@'):
                # Author-only substring. Exists because the bare-text branch below searches
                # title, author AND narrator at once, so 'james baldwin' returns both the
                # biography (title) and the novel (author). Click-to-filter on an author emits
                # this form for the same reason — see _on_item_clicked.
                name = text[1:]
                matched = [b for b in source
                           if _diacritic_aware_find(name, (b.author or "").lower())]
                self._filter_no_match = not matched
                books = matched if matched else list(source)
            else:
                matched = [
                    b for b in source
                    if _diacritic_aware_find(text, (b.title or "").lower())
                    or _diacritic_aware_find(text, (b.author or "").lower())
                    or _diacritic_aware_find(text, (b.narrator or "").lower())
                    or (b.year is not None and len(text) == 4 and text.isdigit() and text == str(b.year))
                ]
                self._filter_no_match = not matched
                books = matched if matched else list(source)
        else:
            self._filter_no_match = False
            books = list(source)

        reverse = self._sort_direction == "descending"
        field = self._sort_field

        def effective_val(b):
            if field == "finished":
                return self._finished_dates.get(b.id)
            if field == "progress":
                return b.progress if b.shows_progress else None
            if field == "last_played":
                return getattr(b, field, None) if b.shows_progress else None
            val = getattr(b, field, None)
            if val is None:
                return None
            if isinstance(val, str) and not val.strip():
                return None
            return val

        def sort_key(b):
            if field == "progress":
                pos = b.progress or 0.0
                dur = b.duration or 0.0
                return pos / dur if dur > 0 else 0.0
            if field == "finished":
                return self._finished_dates.get(b.id, dt.min)
            if field == "date_added":
                # A batch scan stamps every book with the same second (360+ share one
                # timestamp), so ties resolve by id — i.e. insertion order.
                return (b.date_added, b.id)
            val = getattr(b, field, None)
            if isinstance(val, str):
                # Diacritics folded for sort order only (2026-09-10 live ask: "Ágota Kristóf
                # and Álvaro Enrigue go after Z. I'd prefer these to be treated as A") — raw
                # codepoint order places every accented letter after plain z. Folding is safe
                # here even for ties (two authors differing only by an accent sort adjacent,
                # in whichever order Python's stable sort already had them) — unlike search,
                # sorting has no "must stay strict for an accented query" requirement.
                return _fold_diacritics(val.lower())
            return val

        have    = [b for b in books if effective_val(b) is not None]
        missing = [b for b in books if effective_val(b) is None]
        have.sort(key=sort_key, reverse=reverse)
        missing.sort(key=lambda b: _fold_diacritics((b.title or "").lower()))
        books = have + missing
        self._filtered = books
        self.filter_empty = self._filter_no_match

    def emit_for_ids(self, ids) -> None:
        """Repaint the rows of several books in one walk of the list."""
        ids = set(ids)
        for row, book in enumerate(self._filtered):
            if book.id in ids:
                idx = self.index(row)
                self.dataChanged.emit(idx, idx, [Qt.DisplayRole])

    def _emit_for_id(self, book_id: int) -> None:
        for row, book in enumerate(self._filtered):
            if book.id == book_id:
                idx = self.index(row)
                self.dataChanged.emit(idx, idx, [Qt.DisplayRole])
                return

    def path_to_index(self, path: str) -> Optional[QModelIndex]:
        for row, book in enumerate(self._filtered):
            if book.path == path:
                return self.index(row)
        return None

    def _id_for_path(self, path: str) -> Optional[int]:
        for book in self._books:
            if book.path == path:
                return book.id
        return None


class BookDelegate(QStyledItemDelegate):
    """
    QStyledItemDelegate for the model/view library rewrite.
    Accepts theme colors as constructor arguments; never resolves them itself.
    """

    def __init__(self, theme: dict, parent=None):
        super().__init__(parent)
        self._apply_theme(theme)
        self.last_event_was_toggle = False
        self.pending_field_filter = None  # (field, value, src_path) or None — src_path is the
        # book the hit-test ran against, checked on consume so a target can't outlive its click
        self._hover_book = None  # book under cursor, for scroll-tick cursor refresh
        self._view_mode = "3 per row"
        self._alt_row_color = QColor(255, 255, 255, 10)  # overridden by _apply_theme
        self._hover_pos = QPoint()
        self._playing_path = ""
        self._is_playing = False
        self._pulse_phase = 0.0
        self._pulse_timer = QTimer(self)
        self._pulse_timer.setInterval(40)
        self._pulse_timer.timeout.connect(self._advance_pulse)
        # Scroll state for 1-per-row and 2-per-row
        # (path, field) → [offset, direction, pause_ticks]  direction: -1=left, 1=right
        self._scroll_state: dict    = {}
        self._scroll_hovered_path   = ""
        # (path, view_mode) → {field: (x, y, w, h, full_text_w)} — see _rect_key for why the
        # key carries the mode. NOTE _scroll_state above stays keyed (path, field), no mode.
        self._scroll_field_rects: dict = {}
        self._scroll_timer = QTimer(self)
        self._scroll_timer.setInterval(40)
        self._scroll_timer.timeout.connect(self._advance_scroll)
        # Hover fade state — List mode only, user-toggleable
        self._hover_fade_mode = "Off"   # "Slow", "Normal", "Fast", "Off"
        self._list_hovered_path = ""
        self._hover_fade: dict = {}     # path → current alpha (0–255)
        self._hover_fade_timer = QTimer(self)
        self._hover_fade_timer.setInterval(self._HOVER_FADE_TICK_MS)  # ~60fps
        self._hover_fade_timer.timeout.connect(self._advance_hover_fade)
        # Set True only for the duration of a single viewport().grab() call (see
        # PanelManager._start_library_entry's open-start grab) so the captured pixmap never
        # freezes a hover highlight or fade trail into a static proxy. Must be read on the
        # DELEGATE INSTANCE, never assigned on the class — see that call site's own comment.
        self._suppress_hover_for_grab = False
        # Keyboard-selection highlight state — fully separate from hover. Path-keyed so it
        # survives a resort/refilter; _kbd_alpha (0–255) is driven by LibraryPanel's fade anim.
        # Used by 1-per-row (tint) and 2/3-per-row/Square (gates the duration/progress overlay,
        # same overlay mouse hover uses — no separate tint there).
        self._kbd_selected_path = None  # str | None
        self._kbd_alpha = 0             # current overlay strength 0–255
        # List-mode-only keyboard highlight: which book the keyboard has "hovered" via
        # on_list_hover_enter/leave, or (Off fade mode) the instant-fill fallback in
        # _paint_list_row. Independent of _kbd_selected_path/_kbd_alpha — List mode ignores
        # those entirely and uses the ordinary mouse-hover machinery instead.
        self._kbd_hover_path = None  # str | None
        # List-mode-only keyboard title/author expand state: which book has a field forced
        # expanded via Left/Right, and which field ("title"/"author"). Reset to None whenever
        # keyboard selection moves to a different row (_on_view_left) — never persisted across
        # rows, mirroring how mouse-hover-leave already resets the mouse-driven equivalent.
        self._kbd_expand_path = None   # str | None
        self._kbd_expand_field = None  # "title" | "author" | None


    def _apply_theme(self, theme: dict) -> None:
        def qc(hex_str, alpha=255):
            h = hex_str.lstrip('#')
            r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
            return QColor(r, g, b, alpha)

        self._pg_bg          = theme.get('library_slider_bg',   theme.get('slider_overall_bg',   '#333333'))
        self._pg_fill        = theme.get('library_slider_fill', theme.get('slider_overall_fill', '#aaaaaa'))
        hc = theme.get('library_item_hover_color', theme.get('accent', '#ffffff'))
        ha = theme.get('library_item_hover_alpha', 0.50)
        self._hover_bg_color = qc(hc, int(ha * 255))
        # List rows are thin, so they take a stronger highlight than 1-per-row's big cards,
        # where a high alpha washes out the metadata text. The trail fades from this too.
        self._list_hover_bg_color = qc(hc, int(min(1.0, ha + self._LIST_HOVER_ALPHA_BOOST) * 255))
        # Keyboard-selection highlight (1-per-row's own tint — the other grid modes reuse the
        # duration/progress overlay instead, and List reuses the mouse hover-fade mechanism; see
        # the CLAUDE.md "Keyboard-selection visual, per view mode" note). Unified onto the SAME
        # color/alpha as mouse hover (2026-09-18, Pryme's own call — "align the keyboard highlight
        # and the mouse highlight... it can simply use the same style as mouse highlight") rather
        # than a separate library_item_keyboard_color/_alpha pair. Full-strength color; the fade
        # animation scales it down via _kbd_alpha in _kbd_fill_color().
        self._kbd_base_color = qc(hc, int(ha * 255))

        self._bg_library     = qc(theme.get('library_bg',          '#1e1e1e'))
        self._grid_bg        = qc(theme.get('library_grid_bg',    theme.get('library_bg', '#1a1a1a')))
        self._row_one        = qc(theme.get('library_row_one',    '#242424'))
        self._row_two        = qc(theme.get('library_row_two',    '#2a2a2a'))
        self._color_title    = qc(theme.get('library_title',      '#ffffff'))
        self._color_author   = qc(theme.get('library_author',     '#aaaaaa'))
        self._color_narrator = qc(theme.get('library_narrator',   '#888888'))
        self._color_year     = qc(theme.get('library_year', theme.get('library_narrator', '#888888')))
        # Placeholder logo color (hex string — render_logo_placeholder_bordered takes a str).
        # placeholder_library is library-grid-tier (optional); falls back through the player tier.
        self._placeholder_color = theme.get('placeholder_library',
            theme.get('placeholder_cover',
                theme.get('library_narrator', theme.get('text', '#888888'))))
        # Reset the rendered-placeholder cache so stale-color pixmaps don't survive a theme switch.
        # Assigned (not .clear()'d) so the first call from __init__ works before the attr exists.
        self._placeholder_cache: dict = {}  # (color, w, h) → QPixmap
        # _sized_cover_cache is intentionally NOT reset here. Unlike _placeholder_cache (which
        # caches theme-COLORED pixmaps, keyed by color), this caches real cover ART pre-scaled to
        # a cell size — nothing about a theme change affects how a cover image should be scaled,
        # and _get_sized_cover's key ((book_id, dev_w, dev_h)) already re-derives from the live
        # DPR at lookup time, so even a screen/DPR change can't return a stale entry. Wiping it
        # here was a defensive copy-paste from the (legitimate) _placeholder_cache reset above,
        # never actually needed. Confirmed live (2026-07-18): with cover-art-based theme mode ON,
        # every book switch calls apply_cover_theme -> a freshly-jittered theme_dict (see
        # cover_theme.py's per-call color jitter) that never equals _active_display_theme, so
        # _on_theme_changed's no-op guard never short-circuits and update_progress_bar_theme (via
        # _apply_stylesheets_deferred) ran on every such switch — wiping every book's warmed
        # sized-cover cache right before the library panel's next open (flush_deferred_restyle
        # runs synchronously at the top of every panel-open flow), forcing a synchronous
        # main-thread LANCZOS re-scale for every visible cell on that first open. Fixed themes
        # didn't reproduce this because a same-name theme hits the no-op guard and this method
        # never re-runs. Only initialized here (not reset) so BookDelegate.__init__'s first call
        # still creates the dict before any lookup.
        if not hasattr(self, '_sized_cover_cache'):
            self._sized_cover_cache = COVERS.new_scaled()  # (book_id, w, h) → QPixmap, pre-scaled to one cell size
        self._color_elapsed  = qc(theme.get('library_elapsed',    '#cccccc'))
        self._color_total    = qc(theme.get('library_total',      '#cccccc'))
        self._color_pct      = qc(theme.get('library_percentage', '#aaaaaa'))
        self._alt_row_color  = self._row_two
        self._color_accent   = qc(theme.get('accent', '#ffffff'))

    def _kbd_fill_color(self) -> QColor:
        """Keyboard-selection overlay color at the current fade strength. The theme's
        configured alpha is the ceiling; _kbd_alpha (0–255) scales it down as the fade runs."""
        c = QColor(self._kbd_base_color)
        c.setAlpha(int(self._kbd_base_color.alpha() * self._kbd_alpha / 255))
        return c

    @Property(QColor)
    def pg_bg(self): return QColor(self._pg_bg)
    @pg_bg.setter
    def pg_bg(self, color): self._pg_bg = color; self.parent().update()

    @Property(QColor)
    def pg_fill(self): return QColor(self._pg_fill)
    @pg_fill.setter
    def pg_fill(self, color): self._pg_fill = color; self.parent().update()

    @Property(QColor)
    def hover_bg_color(self): return self._hover_bg_color
    @hover_bg_color.setter
    def hover_bg_color(self, color): self._hover_bg_color = color; self.parent().update()

    @Property(QColor)
    def bg_library(self): return self._bg_library
    @bg_library.setter
    def bg_library(self, color): self._bg_library = color; self.parent().update()

    @Property(QColor)
    def grid_bg(self): return self._grid_bg
    @grid_bg.setter
    def grid_bg(self, color): self._grid_bg = color; self.parent().update()

    @Property(QColor)
    def row_one(self): return self._row_one
    @row_one.setter
    def row_one(self, color): self._row_one = color; self.parent().update()

    @Property(QColor)
    def row_two(self): return self._row_two
    @row_two.setter
    def row_two(self, color): self._row_two = color; self.parent().update()

    @Property(QColor)
    def color_title(self): return self._color_title
    @color_title.setter
    def color_title(self, color): self._color_title = color; self.parent().update()

    @Property(QColor)
    def color_author(self): return self._color_author
    @color_author.setter
    def color_author(self, color): self._color_author = color; self.parent().update()

    @Property(QColor)
    def color_narrator(self): return self._color_narrator
    @color_narrator.setter
    def color_narrator(self, color): self._color_narrator = color; self.parent().update()

    @Property(QColor)
    def color_elapsed(self): return self._color_elapsed
    @color_elapsed.setter
    def color_elapsed(self, color): self._color_elapsed = color; self.parent().update()

    @Property(QColor)
    def color_total(self): return self._color_total
    @color_total.setter
    def color_total(self, color): self._color_total = color; self.parent().update()

    @Property(QColor)
    def color_pct(self): return self._color_pct
    @color_pct.setter
    def color_pct(self, color): self._color_pct = color; self.parent().update()

    @Property(QColor)
    def alt_row_color(self): return self._alt_row_color
    @alt_row_color.setter
    def alt_row_color(self, color): self._alt_row_color = color; self.parent().update()

    @Property(QColor)
    def color_accent(self): return self._color_accent
    @color_accent.setter
    def color_accent(self, color): self._color_accent = color; self.parent().update()

    def update_theme(self, theme: dict) -> None:
        self._apply_theme(theme)

    # ── Public API ──────────────────────────────────────────────────────────

    def set_view_mode(self, mode: str) -> None:
        self._view_mode = mode
        self._update_pulse_timer()

    def _rect_key(self, path: str):
        """Key into _scroll_field_rects. Composite (path, view_mode) because each mode paints the
        same book's fields at DIFFERENT coordinates and with a different field SET — 1-per-row is
        the only mode writing narrator/year, and text_x/text_w differ per mode (1-per-row's text
        column starts at r.x()+112, 2-per-row's at the cover's left edge). Keyed on the LIVE
        self._view_mode at call time so a read can never resolve against another mode's geometry;
        a mode's entries simply become unreachable on switch rather than needing to be wiped.

        Deliberately the raw mode string, NOT a collapsed grid key: "3 per row" and "Square"
        currently produce identical text rects (same _GRID_MARGINS, same FONT_SIZES), so
        collapsing them would work today — but that equivalence is hand-maintained across
        _GRID_MARGINS/FONT_SIZES/ITEM_DIMENSIONS and has already been silently invalidated once
        (the margins were unified after the comment at the top of this file was written)."""
        return (path, self._view_mode)

    def rename_path(self, old: str, new: str) -> None:
        """A relink moved a book to a new folder: carry every per-book state this delegate
        keys by path over to the new path (folder-watch spec 5.3), so the keyboard highlight,
        the hover fade, the marquee and a pending click-to-filter stay with their book."""
        if not old or old == new:
            return
        def swap(v):
            return new if v == old else v
        self._playing_path = swap(self._playing_path)
        self._scroll_hovered_path = swap(self._scroll_hovered_path)
        self._list_hovered_path = swap(self._list_hovered_path)
        self._kbd_selected_path = swap(self._kbd_selected_path)
        self._kbd_hover_path = swap(self._kbd_hover_path)
        self._kbd_expand_path = swap(self._kbd_expand_path)
        self._scroll_state = {(swap(k[0]),) + tuple(k[1:]): v
                              for k, v in self._scroll_state.items()}
        self._scroll_field_rects = {(swap(k[0]),) + tuple(k[1:]) if isinstance(k, tuple)
                                    else swap(k): v
                                    for k, v in self._scroll_field_rects.items()}
        if old in self._hover_fade:
            self._hover_fade[new] = self._hover_fade.pop(old)
        if self.pending_field_filter and self.pending_field_filter[2] == old:
            f, v, _ = self.pending_field_filter
            self.pending_field_filter = (f, v, new)

    def set_playing_path(self, path: str) -> None:
        self._playing_path = path or ""
        self._update_pulse_timer()

    def _update_pulse_timer(self) -> None:
        should_run = self._view_mode == "List" and bool(self._playing_path) and self._is_playing
        if should_run and not self._pulse_timer.isActive():
            self._pulse_timer.start()
        elif not should_run and self._pulse_timer.isActive():
            self._pulse_timer.stop()
            self._pulse_phase = 0.0

    def set_is_playing(self, playing: bool) -> None:
        self._is_playing = playing
        self._update_pulse_timer()

    def _advance_pulse(self) -> None:
        self._pulse_phase = (self._pulse_phase + 0.01) % 1.0
        vp = getattr(self, '_viewport', None)
        if vp:
            vp.update()

    def set_viewport(self, vp) -> None:
        self._viewport = vp

    # ── Hover fade (List mode) ───────────────────────────────────────────────

    def set_hover_fade_enabled(self, mode: str) -> None:
        self._hover_fade_mode = mode
        if mode == "Off":
            self._list_hovered_path = ""
            self._hover_fade.clear()
            self._hover_fade_timer.stop()

    def on_list_hover_enter(self, path: str) -> None:
        if self._hover_fade_mode == "Off":
            return
        self._list_hovered_path = path
        self._hover_fade[path] = self._hover_fade.get(path, 0)
        if not self._hover_fade_timer.isActive():
            self._hover_fade_timer.start()

    def on_list_hover_leave(self, path: str) -> None:
        if self._hover_fade_mode == "Off":
            return
        if self._list_hovered_path == path:
            self._list_hovered_path = ""
        if path not in self._hover_fade:
            self._hover_fade[path] = self._list_hover_bg_color.alpha()
        if not self._hover_fade_timer.isActive():
            self._hover_fade_timer.start()

    _LIST_HOVER_ALPHA_BOOST = 0.10
    # Trail length per Look setting, independent of the theme's hover alpha. It used to step
    # down a fixed alpha per tick, so a low-alpha theme's trail was both fainter and shorter
    # (0.15 lasted ~0.2s on Slow). These durations match what the default 0.50 gave then.
    _HOVER_FADE_OUT_MS = {"Slow": 700, "Normal": 420, "Fast": 300}
    _HOVER_FADE_TICK_MS = 16

    def _hover_fade_step_out(self, target_alpha: int) -> float:
        # Fractional, so the fade length doesn't drift with alpha through integer rounding;
        # _hover_fade holds floats and the painter rounds.
        duration = self._HOVER_FADE_OUT_MS.get(self._hover_fade_mode, 260)
        return target_alpha * self._HOVER_FADE_TICK_MS / duration

    def _advance_hover_fade(self) -> None:
        target_alpha = self._list_hover_bg_color.alpha()
        step_in  = 25
        step_out = self._hover_fade_step_out(target_alpha)
        changed = False
        hovered_path = self._list_hovered_path
        for path in list(self._hover_fade):
            current = self._hover_fade[path]
            if path == hovered_path:
                new = min(target_alpha, current + step_in)
            else:
                new = max(0.0, current - step_out)
            if new != current:
                self._hover_fade[path] = new
                changed = True
            if new <= 0 and path != hovered_path:
                del self._hover_fade[path]
        if not self._hover_fade:
            self._hover_fade_timer.stop()
        if changed:
            vp = getattr(self, '_viewport', None)
            if vp:
                vp.update()

    # ── Hover-scroll ────────────────────────────────────────────────────────

    _SCROLL_PX       = 0.8   # pixels per tick
    _SCROLL_PAUSE    = 50    # ticks to pause at each end (~1.2s at 40ms)
    _SCROLL_PAUSE_START = 10 # longer initial pause before first scroll

    def on_hover_enter(self, path: str) -> None:
        if self._view_mode not in ("1 per row", "2 per row", "3 per row", "Square"):
            return
        self._scroll_hovered_path = path
        # Clear state for any other path
        self._scroll_state = {k: v for k, v in self._scroll_state.items() if k[0] == path}
        self._start_scroll_for_path(path)

    def on_hover_leave(self) -> None:
        if not self._scroll_hovered_path:
            return
        keys = [k for k in self._scroll_state if k[0] == self._scroll_hovered_path]
        for k in keys:
            del self._scroll_state[k]
        self._scroll_hovered_path = ""
        if not self._scroll_state:
            self._scroll_timer.stop()
        vp = getattr(self, '_viewport', None)
        if vp:
            vp.update()

    def on_hover_move(self, path: str, viewport_pos) -> None:
        if self._view_mode not in ("1 per row", "2 per row", "3 per row", "Square"):
            return
        rects = self._scroll_field_rects.get(self._rect_key(path), {})
        field_under = None
        for field, (fx, fy, fw, fh, _) in rects.items():
            if fx <= viewport_pos.x() < fx + fw and fy <= viewport_pos.y() < fy + fh:
                field_under = field
                break
        self._start_scroll_for_path(path, field_override=field_under)

    def _start_scroll_for_path(self, path: str, field_override: str = None) -> None:
        rects = self._scroll_field_rects.get(self._rect_key(path), {})
        if not rects:
            return
        elided = {f for f, (_, _, fw, _, ftw) in rects.items() if ftw > fw}
        if not elided:
            return
        if field_override and field_override in elided:
            target = field_override
        else:
            for candidate in ("title", "author", "narrator"):
                if candidate in elided:
                    target = candidate
                    break
            else:
                return
        # Switch target: remove other fields for this path, keep existing state for target
        to_remove = [k for k in self._scroll_state if k[0] == path and k[1] != target]
        for k in to_remove:
            del self._scroll_state[k]
        if (path, target) not in self._scroll_state:
            # [offset, direction, pause_ticks]
            self._scroll_state[(path, target)] = [0.0, -1, self._SCROLL_PAUSE_START]
        if not self._scroll_timer.isActive():
            self._scroll_timer.start()

    def _advance_scroll(self) -> None:
        if not self._scroll_state:
            self._scroll_timer.stop()
            return
        changed = False
        for key, state in list(self._scroll_state.items()):
            path, field = key
            rects = self._scroll_field_rects.get(self._rect_key(path), {})
            if field not in rects:
                # Also the self-heal for a view-mode switch with a live marquee: _scroll_state
                # is keyed (path, field) with no mode, so after a switch this lookup resolves
                # to the NEW mode's key, which either doesn't exist yet (cell not repainted) or
                # lacks the field (e.g. narrator, which only 1-per-row writes) — either way the
                # stale entry drops within one 40ms tick, and the empty-dict guard at the top
                # of this method then stops the timer.
                del self._scroll_state[key]
                continue
            _, _, fw, _, ftw = rects[field]
            max_scroll = ftw - fw
            if max_scroll <= 0:
                del self._scroll_state[key]
                continue
            offset, direction, pause = state
            if pause > 0:
                state[2] -= 1
                continue
            offset += direction * self._SCROLL_PX
            if offset <= -max_scroll:
                offset = -max_scroll
                state[1] = 1
                state[2] = self._SCROLL_PAUSE
            elif offset >= 0:
                offset = 0.0
                state[1] = -1
                state[2] = self._SCROLL_PAUSE
            state[0] = offset
            changed = True
        if changed:
            # Text moved under a possibly-stationary cursor — refresh the hand/arrow cursor at
            # the last known pointer position so it tracks what's actually under the mouse now
            # (a name → hand, the gap between names → arrow), not what was there at the last
            # mouse-move. The grab itself is always correct at click time; this keeps the
            # affordance honest while the marquee scrolls.
            self._refresh_hover_cursor()
            vp = getattr(self, '_viewport', None)
            if vp:
                vp.update()

    def _refresh_hover_cursor(self) -> None:
        """Re-decide the viewport cursor for the currently-hovered book at the last known
        pointer pos. Driven by _advance_scroll so a stationary cursor over a scrolling
        multi-value field flips hand↔arrow as names/gaps pass under it. Mirrors the
        mouse-move cursor logic in LibraryPanel.eventFilter, routed through the same
        _field_filter_target_at so the two never diverge.

        Scoped to only touch the cursor while the pointer is over one of this book's
        author/narrator/year field rects — so it never clobbers the cursor the mouse-move
        handler set elsewhere (e.g. over the time label, or a different row)."""
        vp = getattr(self, '_viewport', None)
        book = getattr(self, '_hover_book', None)
        if vp is None or book is None:
            return
        if self._view_mode not in ("1 per row", "2 per row"):
            return
        if self._filterable_field_at(book.path, self._hover_pos) is None:
            return  # pointer not over any field of this book — leave the cursor as-is
        if self._field_filter_target_at(book, self._hover_pos):
            vp.setCursor(Qt.PointingHandCursor)
        else:
            vp.setCursor(Qt.ArrowCursor)

    def sizeHint(self, option, index):
        dim = ITEM_DIMENSIONS.get(self._view_mode, ITEM_DIMENSIONS["3 per row"])
        return QSize(dim["w"], dim["h"])

    # ── Paint dispatch ──────────────────────────────────────────────────────

    def paint(self, painter, option, index):
        book     = index.data(ROLE_BOOK)
        cover    = index.data(ROLE_COVER)
        hovered  = index.data(ROLE_HOVERED) or False
        show_rem = index.data(ROLE_SHOW_REM)
        if show_rem is None:
            show_rem = True
        live_pos = index.data(ROLE_LIVE_POS) or 0.0
        live_dur = index.data(ROLE_LIVE_DUR) or 0.0

        if book is None:
            return

        painter.save()
        painter.setClipRect(option.rect)

        if self._view_mode == "1 per row":
            self._paint_one_per_row(painter, option, index, book, cover, hovered, show_rem, live_pos, live_dur)
        elif self._view_mode == "2 per row":
            self._paint_two_per_row(painter, option, index, book, cover, hovered, show_rem, live_pos, live_dur)
        elif self._view_mode in ("3 per row", "Square"):
            self._paint_grid_cell(painter, option, index, book, cover, hovered, show_rem, live_pos, live_dur)
        elif self._view_mode == "List":
            self._paint_list_row(painter, option, index, book, hovered, show_rem, live_pos, live_dur)

        painter.restore()

    # ── editorEvent — toggle remaining/total on time label click ────────────

    def editorEvent(self, event, model, option, index):
        from PySide6.QtCore import QEvent as _QEvent
        if event.type() not in (_QEvent.Type.MouseButtonPress, _QEvent.Type.MouseButtonRelease):
            return False

        book = index.data(ROLE_BOOK)
        if not book:
            return False

        # Click-to-filter and the time-label toggle are LEFT-button interactions only.
        # Right-click in this view belongs to the context menu (setContextMenuPolicy(
        # Qt.CustomContextMenu) -> customContextMenuRequested -> _on_context_menu ->
        # detail_requested, which opens Book Detail); middle-click is unbound.
        #
        # Without this guard a right-click whose cursor happened to sit over author/narrator/
        # year text ran the hit-test and armed pending_field_filter — but right-click never
        # emits QListView.clicked, so _on_item_clicked never consumed it. The orphaned target
        # then survived arbitrarily long (54s and ~986 repaints in the captured case) until the
        # next LEFT-click on blank space, which applied an unrelated book's metadata as a
        # filter. Reported as "clicking blank space to load a book filters some other book's
        # author" (2026-07-30; full trace in NOTES.md).
        #
        # Guard on the BUTTON, not the event type: the press-vs-release distinction below is
        # about WHEN to act, not WHETHER.
        if event.button() != Qt.LeftButton:
            return False

        if self._view_mode in ("1 per row", "2 per row", "List"):
            # List author click-to-filter routes through the same flag+poll as grid;
            # _field_filter_target_at needs `option` for the List branch (grid ignores it).
            target = self._field_filter_target_at(book, event.pos(), option)
            if target:
                if event.type() == _QEvent.Type.MouseButtonRelease:
                    # book.path travels with the target so _on_item_clicked can verify it is
                    # consumed by the same click that armed it — see the guard there.
                    self.pending_field_filter = (target[0], target[1], book.path)
                return True

        live_pos = index.data(ROLE_LIVE_POS) or 0.0
        live_dur = index.data(ROLE_LIVE_DUR) or 0.0
        # Without a progress there is no time left to switch to: the click opens the book.
        if live_pos <= 0 or live_dur <= 0 or not book.shows_progress:
            return False

        hit = self._time_label_rect(option, index)
        if hit and hit.contains(event.pos()):
            if event.type() == _QEvent.Type.MouseButtonRelease:
                model.toggle_show_remaining(book.id)
                self.last_event_was_toggle = True
            return True
        return False

    # ── Playback resolution ──────────────────────────────────────────────────

    @staticmethod
    def _pct_str(pct: float) -> str:
        """Format a 0-1 ratio as the library's whole-number percentage.

        Derives from the SAME number the transport bar's label shows, then drops the decimal —
        `round(x, 1)` first (what the label displays, app.py `_update_ui_sync`), `int()` second.
        Truncating the raw value instead put the two displays one point apart whenever the true
        percentage landed in [N.95, N+1): the label had already rounded up to (N+1).0% while the
        library still truncated down to N%. Reported live 2026-07-31 with a header reading 6.0%
        over a library row reading 5%.

        Same defect class as the percentage-label tween documented in CLAUDE.md — two displays
        of one number disagreeing because one truncates what the other rounds. Truncation
        itself is correct and deliberate: 0.6% reads 0%, 1.9% reads 1%.
        """
        return f"{int(round(pct * 100, 1))}%"

    def _resolve_playback(self, book, live_pos: float, live_dur: float) -> tuple:
        """Returns (pos, dur, dur_disp, pct, has_progress, speed)"""
        has_progress = book.shows_progress
        pos = live_pos if live_pos > 0 else (book.progress or 0.0)
        dur = live_dur if live_dur > 0 else (book.duration or 0.0)
        speed = (book.speed or 1.0) if has_progress else 1.0
        dur_disp = dur / speed if has_progress else dur
        pct = min(1.0, pos / dur) if has_progress and dur > 0 else 0.0
        return pos, dur, dur_disp, pct, has_progress, speed

    # ── Mode painters ───────────────────────────────────────────────────────

    def _paint_one_per_row(self, painter, option, index, book, cover, hovered, show_rem, live_pos, live_dur):
        r = option.rect

        painter.fillRect(r, self._row_one if index.row() % 2 == 0 else self._row_two)
        if hovered:
            painter.fillRect(r, self._hover_bg_color)
        if book.path == self._kbd_selected_path and self._kbd_alpha > 0:
            painter.fillRect(r, self._kbd_fill_color())

        # Cover (100×151, margins 4,4)
        cover_w, cover_h = 100, 151
        cover_rect = QRect(r.x() + 4, r.y() + 4, cover_w, cover_h)
        row_bg = self._row_one if index.row() % 2 == 0 else self._row_two
        if hovered:
            ha = self._hover_bg_color.alphaF()
            def _blend(base, over, a):
                return int(base * (1 - a) + over * a)
            cover_bg = QColor(
                _blend(row_bg.red(),   self._hover_bg_color.red(),   ha),
                _blend(row_bg.green(), self._hover_bg_color.green(), ha),
                _blend(row_bg.blue(),  self._hover_bg_color.blue(),  ha),
            )
        else:
            cover_bg = row_bg
        self._draw_cover(painter, cover_rect, cover, book, square=False, bg=cover_bg)

        pos, dur, dur_disp, pct, has_progress, speed = self._resolve_playback(book, live_pos, live_dur)

        # Reserve the vertical scrollbar's gutter so right-aligned time/percentage and the text
        # column width don't shift by SCROLLBAR_EXTENT when filtering toggles the scrollbar. Use
        # this stable right edge in place of r.right() for all right-aligned content below.
        stable_right = self._row_stable_right(r)
        text_x = r.x() + 4 + cover_w + 8
        text_w = stable_right - text_x + 2

        # Bottom block uses these; fm_time is read again below for the time row. (The bottom
        # block is bottom-anchored to r.bottom() and recomputes its own bar_y/time_y — the
        # text zone no longer needs to derive a text_bottom, since fields now pack from the
        # top by fixed heights rather than filling the space down to the bottom block.)
        BAR_H  = 6
        PAD    = 4
        self._set_font(painter, mode=self._view_mode, field="elapsed")
        fm_time = painter.fontMetrics()

        # Zone 2 — text block, packed downward from the top
        text_y = r.y() + PAD

        # Fixed, RESERVED slots per field TYPE. Each of the four metadata rows always owns the
        # same vertical position whether or not the others are present — a missing field leaves
        # its slot empty rather than letting later fields slide up. So a book with no narrator
        # renders title / author / <gap> / year, with year still in its own row. The slot y is
        # the cumulative sum of every PRECEDING slot's height + gap, computed unconditionally
        # from each field type's own font (not from which fields happen to exist). FIELD_GAP=8
        # reproduces the previous full-metadata spacing (title@4, author@31, narrator@58,
        # year@84) so a fully-populated book doesn't shift.
        FIELD_GAP = 8
        SLOT_ORDER = ("title", "author", "narrator", "year")
        values = {
            "title":    book.title or "",
            "author":   book.author or "",
            "narrator": book.narrator or "",
            "year":     str(book.year) if book.year else "",
        }
        color_map = {
            "title":    self._color_title,
            "author":   self._color_author,
            "narrator": self._color_narrator,
            "year":     self._color_year,
        }

        # Reserve each slot's y up front, walking ALL types regardless of population.
        slot_y = {}
        row_text_y = text_y
        for slot in SLOT_ORDER:
            self._set_font(painter, mode=self._view_mode, field=slot)
            slot_y[slot] = row_text_y
            row_text_y += painter.fontMetrics().height() + FIELD_GAP

        field_rects = {}
        for field in SLOT_ORDER:
            value = values[field]
            if not value:
                continue  # slot stays empty and reserved; later fields keep their own y
            self._set_font(painter, mode=self._view_mode, field=field)
            fm = painter.fontMetrics()
            full_w = fm.horizontalAdvance(value)
            line_h = fm.height()
            row_text_y = slot_y[field]
            field_rects[field] = (text_x, row_text_y, text_w, line_h, full_w)
            painter.setPen(color_map[field])
            offset = self._scroll_state.get((book.path, field), [None])[0] if (book.path, field) in self._scroll_state else None
            clip_rect = QRect(text_x, row_text_y, text_w, line_h)
            if offset is not None and full_w > text_w:
                painter.save()
                painter.setClipRect(clip_rect)
                painter.drawText(text_x + int(offset), row_text_y + fm.ascent(), value)
                painter.restore()
            else:
                painter.drawText(text_x, row_text_y + fm.ascent(), fm.elidedText(value, Qt.ElideRight, text_w))
        self._scroll_field_rects[self._rect_key(book.path)] = field_rects

        # Bottom block
        HPAD = -2
        VPAD = 8
        bar_y  = r.bottom() - VPAD - BAR_H
        time_y = max(r.y() + PAD, bar_y - VPAD - fm_time.height())
        baseline     = time_y + fm_time.ascent() # vertical center against bar

        if has_progress:
            elapsed_str = self._fmt(pos / speed)
            right_str   = f"-{self._fmt((dur - pos) / speed)}" if show_rem else self._fmt(dur_disp)

            # Time row
            painter.setPen(self._color_elapsed)
            painter.drawText(text_x, baseline, elapsed_str)

            self._set_font(painter, mode=self._view_mode, field="total")
            fm_total = painter.fontMetrics()
            right_w  = fm_total.horizontalAdvance(right_str)
            painter.setPen(self._color_total)
            painter.drawText(stable_right - HPAD - right_w, baseline, right_str)

            # Bar row
            bar_rect = QRect(text_x, bar_y, 147, BAR_H)
            self._draw_progress_bar(painter, bar_rect, pct)

            # Percentage — same row as bar, right of bar
            pct_str = self._pct_str(pct)
            self._set_font(painter, mode=self._view_mode, field="percentage")
            fm_pct  = painter.fontMetrics()
            pct_y   = bar_y + (BAR_H - fm_pct.height()) // 2 + fm_pct.ascent()
            painter.setPen(self._color_pct)
            pct_w = fm_pct.horizontalAdvance(pct_str)
            painter.drawText(stable_right - HPAD - pct_w, pct_y, pct_str)
        else:
            # No progress — total time at bar row, right-aligned
            dur_str  = self._fmt(dur_disp)
            self._set_font(painter, mode=self._view_mode, field="total")
            fm_total = painter.fontMetrics()
            dur_w    = fm_total.horizontalAdvance(dur_str)
            no_prog_y = bar_y + (BAR_H - fm_total.height()) // 2 + fm_total.ascent()
            painter.setPen(self._color_total)
            painter.drawText(stable_right - HPAD - dur_w, no_prog_y, dur_str)

    # Column-aware left margin for 2-per-row (index.row() % 2 gives the visual column, since
    # BookModel is a flat list and IconMode wraps it — same reasoning already established for
    # keyboard-nav column math). A UNIFORM per-cell margin can only ever produce a middle gap
    # that's DOUBLE the outer margin (gap = right_of_col0 + left_of_col1, and symmetric L=R
    # margins force that to 2L) — verified algebraically before implementing, see NOTES.md.
    # The user wanted a middle gap SMALLER than the outer margins (16px vs the outer margin),
    # which is structurally impossible without per-column margins — the first time this
    # codebase has needed that (Square/3-per-row only ever needed a uniform margin). Column 0:
    # left=19, right=8. Column 1: left=8, right=19. Both sum with cover_w=118 to cell_w=145
    # (verified: 19+118+8=145, 8+118+19=145), and the full row (19+118+8 + 8+118+19) sums to
    # 290 — the real usable width after QListView's 1px frameWidth on each side (292-2=290),
    # not the naive 292 nominal viewport width (see ITEM_DIMENSIONS' "2 per row" comment for
    # why an exact 292 match collapsed the grid to 1 column live). Middle gap stays exactly
    # 16px (right_of_col0 + left_of_col1 = 8+8) as originally chosen.
    # 2026-07-10: cover grown 118->128 (see _paint_two_per_row / ITEM_DIMENSIONS). Margin split
    # (9, 8) [16px middle gap] read as too tight in the middle relative to the outer edges once
    # live — shifted 2px from the middle to the outer margins: (11, 6) gives an 11px outer /
    # 12px middle split, close to even rather than the middle being visibly narrower.
    # cell_w=145 unchanged (11+128+6=145, 6+128+11=145).
    _TWO_PER_ROW_LEFT_MARGIN = (11, 6)

    def _paint_two_per_row(self, painter, option, index, book, cover, hovered, show_rem, live_pos, live_dur):
        r = option.rect
        # No separate keyboard-selection tint here — the duration/progress overlay below
        # already indicates the active book, same as it does for mouse hover.
        is_kbd_selected = book.path == self._kbd_selected_path and self._kbd_alpha > 0
        painter.fillRect(r, self._grid_bg)

        # Cover (128×195, column-aware left margin; top=0 so the true first row sits flush
        # with the viewport top — the freed space falls to the bottom margin instead, same
        # boundary-margin swap already applied to Square mode). Grown from 118x180 (2026-07-10),
        # same aspect ratio (128/195~=0.656 vs 118/180~=0.656), solved together with cell_h
        # (see ITEM_DIMENSIONS' "2 per row" comment for the full system this was derived from —
        # 2*cell_h+top_push=477 exactly, no 3rd-row sliver, ~3px top gutter). text_y/text_w and
        # the title->author gap below were then hand-nudged live (final values, not derived
        # arithmetically) to land the trailing gap after the author line where it read right —
        # confirmed live and in Photopea; do not "correct" these against fresh arithmetic.
        col = index.row() % 2
        cover_x = r.x() + self._TWO_PER_ROW_LEFT_MARGIN[col]
        cover_y = r.y()
        cover_w, cover_h = 128, 195
        cover_rect = QRect(cover_x, cover_y, cover_w, cover_h)
        self._draw_cover(painter, cover_rect, cover, book, square=False, bg=self._grid_bg)

        # Title and author below cover
        text_x = cover_x
        text_w = cover_w - 2
        text_y = cover_y + cover_h + 1

        field_rects = {}
        title_h = self._draw_scrollable_field(
            painter, path=book.path, field="title", value=book.title or "",
            x=text_x, y=text_y, w=text_w, color=self._color_title, field_rects=field_rects)
        text_y += title_h + 0
        self._draw_scrollable_field(
            painter, path=book.path, field="author", value=book.author or "",
            x=text_x, y=text_y, w=text_w, color=self._color_author, field_rects=field_rects)
        self._scroll_field_rects[self._rect_key(book.path)] = field_rects

        # Hover overlay over cover rect — also shown for the keyboard-selected row, same as a
        # mouse hover would, so duration/progress is visible while navigating with the keys.
        if hovered or is_kbd_selected:
            self._draw_hover_overlay(painter, cover_rect, book, show_rem, live_pos, live_dur, large=True)

    def _draw_scrollable_field(self, painter, *, path, field, value, x, y, w, color, field_rects, center=False) -> int:
        """Draw one text field: elide at rest, scroll the active hovered field if it overflows.
        Records field_rects[field] = (x, y, w, line_h, full_w) (caller owns the final
        self._scroll_field_rects[self._rect_key(path)] = field_rects assignment — note the
        mode-scoped key). Returns the line height.
        When center=True and the text fits (no scroll), it is horizontally centered in w.
        Modeled on the original 1-/2-per-row per-field draw."""
        self._set_font(painter, mode=self._view_mode, field=field)
        fm = painter.fontMetrics()
        line_h = fm.height()
        full_w = fm.horizontalAdvance(value)
        field_rects[field] = (x, y, w, line_h, full_w)
        painter.setPen(color)
        offset = self._scroll_state.get((path, field), [None])[0] if (path, field) in self._scroll_state else None
        if offset is not None and full_w > w:
            painter.save()
            painter.setClipRect(QRect(x, y, w, line_h))
            painter.drawText(x + int(offset), y + fm.ascent(), value)
            painter.restore()
        elif center and full_w <= w:
            painter.drawText(QRect(x, y, w, line_h), Qt.AlignHCenter | Qt.AlignVCenter, value)
        else:
            painter.drawText(x, y + fm.ascent(), fm.elidedText(value, Qt.ElideRight, w))
        return line_h

    # Per-mode grid-cell margins (left, top, right, bottom), shared by the has_cover and
    # no-cover branches of _paint_grid_cell and by _cover_rect/cover_cell_size (all four MUST
    # stay in lockstep — see cover_cell_size's docstring). Reverted to the shared 96x95 values
    # for both modes — see the ITEM_DIMENSIONS comment on why the 94x94 attempt was reverted.
    _GRID_MARGINS = {
        # Square: top=0/bottom=4 (not top=2/bottom=2). Mid-list row gap is unaffected either
        # way (bottom_of_row_N + top_of_row_N+1 = 4 in both cases) — the difference only shows
        # at the very first/last row, which has no neighbor to pair its margin with. With
        # top=2/bottom=2, the true first row sat 2px (not 4) from the viewport's own top edge,
        # and the true last row had only 2px (not 4) below it at the real scroll maximum —
        # exactly what surfaced as an inconsistent boundary margin once the row-alignment
        # (viewport-height) fix made the boundary actually reachable and visible cleanly.
        # top=0/bottom=4 puts the full 4px where it visually belongs: nothing above the first
        # row (that space is owned by _apply_view_mode's Square-only setViewportMargins top
        # instead), the full 4px below the last row. Cover size is unchanged (95-0-4=91,
        # matching the unchanged 91px width — still a true square).
        "Square":    (4, 0, 0, 4),
        "3 per row": (4, 0, 0, 4),
    }

    def _paint_grid_cell(self, painter, option, index, book, cover, hovered, show_rem, live_pos, live_dur):
        r = option.rect
        # No separate keyboard-selection tint here — the duration/progress overlay below
        # already indicates the active book, same as it does for mouse hover.
        is_kbd_selected = book.path == self._kbd_selected_path and self._kbd_alpha > 0
        painter.fillRect(r, self._grid_bg)
        square = (self._view_mode == "Square")
        has_cover = cover is not None and not cover.isNull()
        left, top, right, bottom = self._GRID_MARGINS.get(self._view_mode, (4, 2, 0, 2))

        if has_cover:
            cover_rect = QRect(r.x() + left, r.y() + top, r.width() - left - right, r.height() - top - bottom)
            self._draw_cover(painter, cover_rect, cover, book, square=square, bg=self._grid_bg)
            # Drop any stale field-rect entry (e.g. book gained a cover after a no-cover paint),
            # else phantom scroll zones would linger on this real-cover cell until restart.
            # Still required after the (path, mode) re-key: this guards a SAME-mode transition
            # (no-cover paint writes text rects → cover resolves async → this branch draws no
            # text and returns early, so nothing would ever overwrite them). Scoped to the
            # current mode now — another mode's entry for this book is unreachable from here
            # anyway, and gets popped by this same line when that mode next repaints the cell.
            self._scroll_field_rects.pop(self._rect_key(book.path), None)
            if hovered or is_kbd_selected:
                self._draw_hover_overlay(painter, cover_rect, book, show_rem, live_pos, live_dur, large=False)
            return

        # No cover: title + author at the top, logo centered below them. The 1px border frames
        # the WHOLE cell area (a square in Square mode), not just the logo. Same margin as the
        # has_cover branch above for a consistent outer edge.
        cell_rect = QRect(r.x() + left, r.y() + top, r.width() - left - right, r.height() - top - bottom)
        painter.fillRect(cell_rect, self._grid_bg)

        field_rects = {}
        text_x = cell_rect.x() + 2
        text_w = cell_rect.width() - 4
        text_y = cell_rect.y() + 3
        title_h = self._draw_scrollable_field(
            painter, path=book.path, field="title", value=book.title or "",
            x=text_x, y=text_y, w=text_w, color=self._color_title, field_rects=field_rects, center=True)
        text_y += title_h + 1
        author_h = self._draw_scrollable_field(
            painter, path=book.path, field="author", value=book.author or "",
            x=text_x, y=text_y, w=text_w, color=self._color_author, field_rects=field_rects, center=True)
        self._scroll_field_rects[self._rect_key(book.path)] = field_rects

        # Logo centered in the area below the text rows.
        logo_top = text_y + author_h + 2
        logo_rect = QRect(cell_rect.x(), logo_top, cell_rect.width(), cell_rect.bottom() - logo_top + 1)
        self._draw_placeholder_logo(painter, logo_rect)

        # 1px border around the whole cell.
        painter.setPen(QColor(self._placeholder_color))
        painter.drawRect(cell_rect.adjusted(0, 0, -1, -1))

        if hovered or is_kbd_selected:
            self._draw_hover_overlay(painter, cell_rect, book, show_rem, live_pos, live_dur, large=False)

    def _row_content_width(self, viewport_width: int) -> int:
        """Stable width a full-width row (List, 1-per-row) lays out to, INDEPENDENT of whether the
        vertical scrollbar is currently shown. The view's width is fixed (the scrollbar takes space
        *inside* it, shrinking the viewport but not the view), so `view.width() - SCROLLBAR_EXTENT`
        reserves the scrollbar's gutter unconditionally — right-aligned content (author, time,
        progress %) then sits at a fixed x whether or not the scrollbar is present. Falls back to the
        live viewport width if the view can't be reached, so paint never breaks."""
        vp = getattr(self, "_viewport", None)
        view = vp.parent() if vp is not None else None
        if view is not None:
            fw = view.frameWidth() if hasattr(view, "frameWidth") else 0
            return view.width() - 2 * fw - SCROLLBAR_EXTENT
        return viewport_width

    def _row_stable_right(self, r: QRect) -> int:
        """The stable right-edge x for a full-width row (reserving the scrollbar gutter), for
        right-aligned content that must NOT drift by SCROLLBAR_EXTENT when the scrollbar toggles.
        Use in place of r.right() for right-aligned draws. Mirrors r.right() semantics (inclusive):
        r.right() == r.x() + r.width() - 1, so stable right == r.x() + stable_width - 1."""
        return r.x() + self._row_content_width(r.width()) - 1

    def _list_author_layout(self, option, book, hover_pos, hovered) -> "_ListLayout":
        """Single source of truth for List-mode title/author geometry (resting, invade, elision).
        Called by _paint_list_row (to draw) and _list_author_segment_at (to hit-test) with the same
        (option, book, hover_pos, hovered), so draw and click can never disagree about where the
        author block is. Pure function of those inputs — reads/writes no leftover state.

        `author_active_rect`/`author_active_disp` are the rect + string the author is actually drawn
        with for THIS state: resting → (author_rect, disp_author); invaded → (full_rect, author).

        Transcribed verbatim from the pre-refactor _paint_list_row geometry block — must stay
        byte-identical to it (see the render-capture gate in the plan's Verification step 0)."""
        r = option.rect

        TIME_W    = QFontMetrics(option.fontMetrics).horizontalAdvance("-00:00:00") + 2
        LEFT_PAD  = 4
        RIGHT_PAD = 4
        # Lay out against a width that RESERVES the vertical scrollbar's space unconditionally, so
        # the right-aligned author + time column don't shift by SCROLLBAR_EXTENT when the scrollbar
        # appears/disappears as the filtered list grows/shrinks. Uses the VIEW width (fixed; the
        # scrollbar takes space inside it, shrinking the viewport but not the view), not the live
        # viewport width r.width() — see _row_content_width.
        content_w = self._row_content_width(r.width())
        AVAILABLE = content_w - LEFT_PAD - RIGHT_PAD - TIME_W

        AUTHOR_BASE = 100
        TITLE_CM    = 4
        BUFFER      = 4

        title  = book.title  or ""
        author = book.author or ""

        # Measure each field in ITS ACTUAL draw font (title 14px bold, author 13px regular per
        # FONT_SIZES["List"], via _set_font), not option.fontMetrics (generic 11pt) — see the
        # _paint_list_row wrong-font fix (d37507c). Base off option.font so family/weight match.
        def _field_fm(field: str) -> QFontMetrics:
            size, bold = FONT_SIZES.get(self._view_mode, {}).get(field, (13, False))
            f = QFont(option.font)
            f.setPixelSize(size)
            f.setBold(bold)
            return QFontMetrics(f)
        fm_title  = _field_fm("title")
        fm_author = _field_fm("author")

        title_text_w  = fm_title.horizontalAdvance(title)
        author_text_w = fm_author.horizontalAdvance(author)

        author_w     = min(author_text_w + BUFFER, AUTHOR_BASE)
        title_max_lw = AVAILABLE - author_w

        if author_text_w + BUFFER > AUTHOR_BASE:
            spare        = max(0, title_max_lw - (title_text_w + TITLE_CM))
            author_w     = min(author_text_w + BUFFER, AUTHOR_BASE + spare)
            title_max_lw = AVAILABLE - author_w

        title_avail = title_max_lw - TITLE_CM

        title_elided  = title_text_w  > title_avail
        author_elided = author_text_w > author_w

        disp_title  = fm_title.elidedText(title,   Qt.ElideRight, title_avail) if title_elided  else title
        disp_author = fm_author.elidedText(author, Qt.ElideRight, author_w)    if author_elided else author

        left       = r.x() + LEFT_PAD + TITLE_CM
        mid        = left + title_avail
        right      = r.x() + LEFT_PAD + AVAILABLE
        title_rect = QRect(left, r.y(), title_avail + 2, r.height())
        author_rect = QRect(mid, r.y(), author_w, r.height())
        time_rect  = QRect(right, r.y(), TIME_W, r.height())

        local_x       = hover_pos.x() - r.x()
        expand_title  = hovered and (left - r.x() <= local_x < mid - r.x()) and title_elided
        # Author invade holds only while the cursor is in the author zone [mid, right). Known
        # limitation (accepted, see DEBT_INVENTORY.md): when an elided MULTI-value author expands,
        # it draws leftward past `mid`, so its FIRST segment sits left of `mid` — unreachable
        # without leaving the zone (which collapses it). It stays clickable in the resting/partly-
        # elided state; this is pre-existing invade geometry, not specific to click-to-filter.
        expand_author = hovered and (mid - r.x() <= local_x < right - r.x()) and author_elided
        full_rect     = QRect(left, r.y(), AVAILABLE - TITLE_CM, r.height())

        if expand_author:
            author_active_rect, author_active_disp = full_rect, author
        else:
            author_active_rect, author_active_disp = author_rect, disp_author

        return _ListLayout(
            title=title, author=author, fm_title=fm_title, fm_author=fm_author,
            disp_title=disp_title, disp_author=disp_author,
            title_rect=title_rect, author_rect=author_rect, full_rect=full_rect,
            expand_title=expand_title, expand_author=expand_author,
            time_rect=time_rect, time_w=TIME_W,
            author_active_rect=author_active_rect, author_active_disp=author_active_disp,
        )

    def _paint_list_row(self, painter, option, index, book, hovered, show_rem, live_pos, live_dur):
        r   = option.rect

        # Alternating row background, then hover on top. The keyboard highlight in List mode
        # reuses this exact same hover mechanism (library_item_hover_color/_alpha, and the
        # Fast/Normal/Slow/Off fade trail) via on_list_hover_enter/leave — see
        # _flash_keyboard_selection_list — rather than the generic tint the other modes use.
        painter.fillRect(r, self._row_one if index.row() % 2 == 0 else self._row_two)
        # _suppress_hover_for_grab forces every row to paint as if nothing has any hover-derived
        # alpha at all — both branches below, not just the currently-hovered row — so a
        # viewport().grab() taken while this flag is set can't freeze a highlight or a mid-fade
        # trail into a static proxy. See PanelManager._start_library_entry.
        if self._suppress_hover_for_grab:
            pass
        elif self._hover_fade_mode != "Off":
            fade_alpha = self._hover_fade.get(book.path, 0)
            if fade_alpha > 0:
                fade_color = QColor(self._list_hover_bg_color)
                fade_color.setAlpha(round(fade_alpha))
                painter.fillRect(r, fade_color)
        elif hovered or book.path == self._kbd_hover_path:
            painter.fillRect(r, self._list_hover_bg_color)

        if book.path == self._playing_path:
            import math
            if self._is_playing:
                alpha = int(120 + 135 * (0.5 + 0.5 * math.sin(self._pulse_phase * 2 * math.pi)))
            else:
                alpha = 255
            stripe_color = QColor(self._color_accent)
            stripe_color.setAlpha(alpha)
            painter.fillRect(QRect(r.x(), r.y(), ACTIVE_BOOK_STRIPE_WIDTH, r.height()), stripe_color)

        pos, dur, dur_disp, pct, has_progress, speed = self._resolve_playback(book, live_pos, live_dur)

        # All title/author layout geometry (resting + invade + elision) is computed in one place
        # so this draw and the click/cursor hit-test (_list_author_segment_at) can never disagree
        # about where the author block is — see _list_author_layout.
        if book.path == self._kbd_expand_path and self._kbd_expand_field:
            # Keyboard-forced expand (Left/Right in _list_key): synthesize a hover_pos inside
            # the target zone and force hovered=True, so _list_author_layout — UNCHANGED —
            # computes expand_title/expand_author exactly as it would for a real mouse hover
            # in that zone. Same code path as mouse hover and as _list_author_segment_at's own
            # synthetic-pos hit-test call; no duplicated geometry/elision logic. A first call
            # with hovered=False gets the real geometry (title_rect/author_rect) without
            # forcing any expand, so the probe point can be placed inside the correct zone.
            geom = self._list_author_layout(option, book, self._hover_pos, False)
            zone_rect = geom.title_rect if self._kbd_expand_field == "title" else geom.author_rect
            probe_pos = QPoint(zone_rect.x() + 1, zone_rect.y() + zone_rect.height() // 2)
            lay = self._list_author_layout(option, book, probe_pos, True)
        else:
            lay = self._list_author_layout(option, book, self._hover_pos, hovered)

        if lay.expand_title:
            self._set_font(painter, mode=self._view_mode, field="title")
            painter.setPen(self._color_title)
            painter.drawText(lay.full_rect, Qt.AlignLeft | Qt.AlignVCenter, lay.title)
        elif lay.expand_author:
            self._set_font(painter, mode=self._view_mode, field="author")
            painter.setPen(self._color_author)
            painter.drawText(lay.full_rect, Qt.AlignRight | Qt.AlignVCenter, lay.author)
        else:
            self._set_font(painter, mode=self._view_mode, field="title")
            painter.setPen(self._color_title)
            painter.drawText(lay.title_rect, Qt.AlignLeft | Qt.AlignVCenter, lay.disp_title)
            self._set_font(painter, mode=self._view_mode, field="author")
            painter.setPen(self._color_author)
            painter.drawText(lay.author_rect, Qt.AlignRight | Qt.AlignVCenter, lay.disp_author)

        time_rect = lay.time_rect

        # Time column — single value, right-aligned; toggle switches elapsed/remaining
        self._set_font(painter, mode=self._view_mode, field="total")
        painter.setPen(self._color_total)
        if has_progress:
            time_str = f"-{self._fmt((dur - pos) / speed)}" if show_rem else self._fmt(dur_disp)
        else:
            time_str = self._fmt(dur_disp)
        painter.drawText(time_rect, Qt.AlignRight | Qt.AlignVCenter, time_str)

    # ── Drawing helpers ─────────────────────────────────────────────────────

    def _get_sized_cover(self, book, cover: QPixmap, target_w: int, target_h: int) -> QPixmap:
        """Returns `cover` pre-scaled close to target_w×target_h (device pixels), aspect
        preserved (NOT expanded/cropped — _draw_cover's square/crop/letterbox branches all
        derive their own crop/inset math from the source's actual proportions, so this must
        stay a plain bounded fit, same as KeepAspectRatio). Cached per (book_id, target size).
        Only shrinks — never upscales a smaller source, which would soften it further."""
        dpr = cover.devicePixelRatio() or 1.0
        dev_w = max(1, round(target_w * dpr))
        dev_h = max(1, round(target_h * dpr))
        key = (book.id, dev_w, dev_h)
        sized = self._sized_cover_cache.get(key)
        if sized is not None:
            return sized
        if cover.width() <= dev_w and cover.height() <= dev_h:
            sized = cover
        else:
            # Expand slightly past the bound (scaled to the larger of the two ratios) so the
            # later crop/letterbox math in _draw_cover still has enough pixels on both axes —
            # a plain bounded KeepAspectRatio fit can leave one axis short of target.
            scale = max(dev_w / cover.width(), dev_h / cover.height())
            new_w = max(1, round(cover.width() * scale))
            new_h = max(1, round(cover.height() * scale))
            sized = self._lanczos_scale(cover, new_w, new_h)
            sized.setDevicePixelRatio(dpr)
        self._sized_cover_cache[key] = sized
        return sized

    @staticmethod
    def _lanczos_qimage(src: QImage, w: int, h: int) -> QImage:
        """The actual PIL LANCZOS+UnsharpMask scale, QImage -> QImage. THREAD-SAFE:
        touches only QImage (a pure raster container, safe off the GUI thread) and PIL
        — deliberately NO QPixmap, so this can run on a CoverLoaderWorker thread to warm
        _sized_cover_cache without blocking the main thread (see the idle-preloader
        sized-warming path). The QImage -> QPixmap conversion is a separate main-thread
        step (see _lanczos_scale, which is the thin main-thread tail around this).

        Format_RGBA8888 before constBits() is mandatory (tightly-packed, no row padding)
        and must not be reordered — see scanner.py's identical conversion.

        LANCZOS is mathematically more correct than bilinear but, unlike Qt's
        SmoothTransformation (bilinear), doesn't ring/overshoot at edges — on flat-color
        graphic covers that overshoot is exactly what reads as "punchy" contrast, so a
        straight LANCZOS swap measurably improves text legibility while looking *less*
        crisp on high-contrast art (confirmed by user A/B at real cell size). A mild
        UnsharpMask after the resize restores some of that edge punch without giving up
        LANCZOS's cleaner text rendering — applied on the RGB channels only, alpha passed
        through untouched so cover edges/transparency aren't affected. Strength is
        deliberately conservative (percent=25): an earlier percent=60 pass was confirmed by
        the user to look "cartoonish"/HDR-filtered — visible haloing on photographic
        gradients (skies, faces) where LANCZOS leaves no real edge for the mask to find, so
        it amplifies noise instead. Do not raise percent without re-checking against
        photographic covers, not just flat-color graphic ones — the latter tolerates much
        more sharpening before artifacts become visible."""
        qimg = src.convertToFormat(QImage.Format.Format_RGBA8888)
        pil_img = Image.frombuffer(
            "RGBA", (qimg.width(), qimg.height()),
            bytes(qimg.constBits()), "raw", "RGBA", 0, 1,
        )
        pil_img = pil_img.resize((max(1, w), max(1, h)), Image.Resampling.LANCZOS)
        r, g, b, a = pil_img.split()
        sharpened = Image.merge("RGB", (r, g, b)).filter(
            ImageFilter.UnsharpMask(radius=0.8, percent=25, threshold=2)
        )
        pil_img = Image.merge("RGBA", (*sharpened.split(), a))
        return QImage(
            pil_img.tobytes(), pil_img.width, pil_img.height, QImage.Format.Format_RGBA8888
        ).copy()

    @staticmethod
    def _lanczos_scale(cover: QPixmap, w: int, h: int) -> QPixmap:
        """Main-thread tail: QPixmap -> QPixmap around the thread-safe _lanczos_qimage.
        Used by _get_sized_cover on the paint path. The single implementation of the scale
        logic lives in _lanczos_qimage — this only bridges QPixmap<->QImage (a GUI-thread
        operation). Do NOT call this off-thread; call _lanczos_qimage there instead."""
        return QPixmap.fromImage(BookDelegate._lanczos_qimage(cover.toImage(), w, h))

    def has_sized_cover(self, book_id: int) -> bool:
        return any(k[0] == book_id for k in self._sized_cover_cache)

    def evict_sized_cover(self, book_id: int) -> None:
        """Drop all cached pre-scaled pixmaps for a book — call whenever its source
        cover in _cover_cache is replaced or evicted, else stale sizes linger."""
        stale = [k for k in self._sized_cover_cache if k[0] == book_id]
        for k in stale:
            del self._sized_cover_cache[k]

    def _draw_cover(self, painter, rect: QRect, cover, book, *, square: bool, bg: QColor = None):
        painter.fillRect(rect, bg if bg is not None else QColor(13, 0, 26))

        if cover and not cover.isNull():
            cover = self._get_sized_cover(book, cover, rect.width(), rect.height())
            if square:
                # Center-crop to fill rect
                src_w, src_h = cover.width(), cover.height()
                side = min(src_w, src_h)
                src_rect = QRect(
                    (src_w - side) // 2,
                    (src_h - side) // 2,
                    side, side
                )
                painter.drawPixmap(rect, cover, src_rect)
            else:
                pw, ph = cover.width(), cover.height()
                if pw > 0 and ph > 0:
                    cell_ratio  = rect.width()  / rect.height()  if rect.height()  > 0 else 1.0
                    cover_ratio = pw / ph
                    ratio_diff = abs(cover_ratio - cell_ratio) / cell_ratio if cell_ratio > 0 else 1.0
                    if ratio_diff < 0.02:
                        # Near-identical ratio — stretch to fill exactly, distortion imperceptible
                        painter.drawPixmap(rect, cover, cover.rect())
                    elif ratio_diff < 0.08:
                        # Close enough — crop to fill (KeepAspectRatioByExpanding)
                        scale = max(rect.width() / pw, rect.height() / ph)
                        sw = int(pw * scale)
                        sh = int(ph * scale)
                        sx = (sw - rect.width())  // 2
                        sy = (sh - rect.height()) // 2
                        src_rect = QRect(
                            int(sx / scale), int(sy / scale),
                            int(rect.width()  / scale), int(rect.height() / scale)
                        )
                        painter.drawPixmap(rect, cover, src_rect)
                    else:
                        # Letterbox — KeepAspectRatio, centred
                        scale = min(rect.width() / pw, rect.height() / ph)
                        dw = int(pw * scale)
                        dh = int(ph * scale)
                        dx = rect.x() + (rect.width()  - dw) // 2
                        dy = rect.y() + (rect.height() - dh) // 2
                        painter.drawPixmap(QRect(dx, dy, dw, dh), cover, cover.rect())
        else:
            # Placeholder: themed Fabulor logo with a 1px border, centered on the received rect.
            # The border is drawn inside the canvas (adjusted(0,0,-1,-1)), so it does not grow rect.
            pm = self._placeholder_pixmap(rect.width(), rect.height())
            if not pm.isNull():
                painter.drawPixmap(rect.x(), rect.y(), pm)

    def _placeholder_pixmap(self, w: int, h: int) -> QPixmap:
        """Cached bordered-logo placeholder sized to w×h. Cache cleared on theme change.
        Used by 1-/2-per-row where the logo fills the whole cover rect with its own border."""
        if w <= 0 or h <= 0:
            return QPixmap()
        key = ("bordered", self._placeholder_color, w, h)
        pm = self._placeholder_cache.get(key)
        if pm is None:
            icon_size = int(min(w, h) * 0.88)
            pm = render_logo_placeholder_bordered(self._placeholder_color, icon_size, w, h)
            self._placeholder_cache[key] = pm
        return pm

    def _draw_placeholder_logo(self, painter, rect: QRect) -> None:
        """Draw the themed logo (no border) centered within rect. Used by the 3-per-row/Square
        no-cover layout, where the border frames the whole cell separately."""
        if rect.width() <= 0 or rect.height() <= 0:
            return
        icon_size = max(1, int(min(rect.width(), rect.height()) * 0.88))
        key = ("logo", self._placeholder_color, icon_size)
        pm = self._placeholder_cache.get(key)
        if pm is None:
            pm = render_logo_placeholder(self._placeholder_color, icon_size)
            self._placeholder_cache[key] = pm
        if pm.isNull():
            return
        dx = rect.x() + (rect.width() - pm.width()) // 2
        dy = rect.y() + (rect.height() - pm.height()) // 2
        painter.drawPixmap(dx, dy, pm)

    def _draw_hover_overlay(self, painter, cover_rect: QRect, book, show_rem, live_pos, live_dur, *, large: bool):
        from PySide6.QtGui import QLinearGradient, QBrush

        pos, dur, dur_disp, pct, has_progress, speed = self._resolve_playback(book, live_pos, live_dur)

        overlay_mode = "2 per row" if large else "3 per row"

        # Measure content height to size overlay precisely
        BAR_H = 6
        HPAD  = 3
        VPAD  = 6

        self._set_font(painter, mode=overlay_mode, field="elapsed")
        fm_time = painter.fontMetrics()

        if has_progress:
            # time row + 2px gap + bar row, plus VPAD top and bottom
            oh_full = VPAD + fm_time.height() + 8 + BAR_H + VPAD
        else:
            # just bar-row height centred on total text, plus VPAD top and bottom
            self._set_font(painter, mode=overlay_mode, field="total")
            fm_total = painter.fontMetrics()
            oh_full = VPAD + max(BAR_H, fm_total.height()) + VPAD

        oh_full = max(oh_full, int(cover_rect.height() * 0.18))  # never shrink below ~18%

        # full_rect is sized/positioned exactly as before this fix — it is the coordinate
        # space all content (text baselines, bar rect) is computed against below, so no
        # drawn element moves from where it used to render. Only the box we actually paint
        # (overlay_rect) is cropped shorter at the top, removing the unused leading space
        # that font line-height reserves above the real glyph ink — the bottom margin was
        # already correct (geometric, not font-based) on both branches and is untouched.
        full_rect = QRect(cover_rect.x(), cover_rect.bottom() - oh_full + 1, cover_rect.width(), oh_full)
        inner = full_rect.adjusted(HPAD, VPAD, -HPAD, -VPAD)

        if has_progress:
            # Topmost content is the time row's baseline (computed the same way the paint
            # code below computes it) — find its ink-top directly rather than estimating
            # leading from font metrics, so the crop is exact regardless of font/string.
            bar_y_probe  = inner.bottom() - BAR_H
            time_y_probe = max(inner.y(), bar_y_probe - 4 - fm_time.height())
            ink_top = time_y_probe + fm_time.ascent() + fm_time.tightBoundingRect("0").top()
        else:
            # Must mirror the bottom-anchored formula used in the actual draw below exactly,
            # or the crop and the real content position disagree.
            ink_bottom_probe = fm_total.tightBoundingRect("0").bottom()
            no_prog_y_probe = inner.bottom() - ink_bottom_probe
            ink_top = no_prog_y_probe + fm_total.tightBoundingRect("0").top()

        desired_overlay_top = ink_top - VPAD
        oh = max(cover_rect.bottom() - desired_overlay_top + 1, BAR_H + 2 * VPAD)
        oh = min(oh, oh_full)
        overlay_rect = QRect(cover_rect.x(), cover_rect.bottom() - oh + 1, cover_rect.width(), oh)

        # Semi-transparent gradient background
        grad = QLinearGradient(overlay_rect.topLeft(), overlay_rect.bottomLeft())
        grad.setColorAt(0.0, QColor(0, 0, 0, 180))
        grad.setColorAt(1.0, QColor(0, 0, 0, 240))
        painter.fillRect(overlay_rect, QBrush(grad))

        if has_progress:
            # Rows bottom-up: bar at inner.bottom(), time row above it
            bar_y  = inner.bottom() - BAR_H
            time_y = bar_y - 4 - fm_time.height()
            time_y = max(inner.y(), time_y)

            # Time row
            elapsed_str = self._fmt(pos / speed)
            right_str   = f"-{self._fmt((dur - pos) / speed)}" if show_rem else self._fmt(dur_disp)

            self._set_font(painter, mode=overlay_mode, field="elapsed")
            fm_time = painter.fontMetrics()
            painter.setPen(self._color_elapsed)
            painter.drawText(inner.x(), time_y + fm_time.ascent(), elapsed_str)

            self._set_font(painter, mode=overlay_mode, field="total")
            fm_total = painter.fontMetrics()
            right_w  = fm_total.horizontalAdvance(right_str)
            painter.setPen(self._color_total)
            painter.drawText(inner.right() - right_w, time_y + fm_total.ascent(), right_str)

            # Bar + percentage on same row, percentage right-aligned
            pct_str = self._pct_str(pct)
            self._set_font(painter, mode=overlay_mode, field="percentage")
            fm_pct = painter.fontMetrics()
            pct_w  = fm_pct.horizontalAdvance(pct_str)
            bar_w  = max(10, inner.width() - pct_w - 4)
            bar_rect = QRect(inner.x(), bar_y, bar_w, BAR_H)
            self._draw_progress_bar(painter, bar_rect, pct)

            pct_y = bar_y + (BAR_H - fm_pct.height()) // 2 + fm_pct.ascent()
            painter.setPen(self._color_pct)
            painter.drawText(inner.right() - pct_w, pct_y, pct_str)

        else:
            # No progress — total duration bottom-anchored on tight ink bounds so its visual
            # bottom margin matches the has_progress bar's flush VPAD margin (both 6px), rather
            # than landing ~2px short from vertical centring.
            self._set_font(painter, mode=overlay_mode, field="total")
            fm_total = painter.fontMetrics()
            dur_str   = self._fmt(dur_disp)
            dur_w     = fm_total.horizontalAdvance(dur_str)
            ink_bottom = fm_total.tightBoundingRect(dur_str).bottom()
            no_prog_y = inner.bottom() - ink_bottom
            painter.setPen(self._color_total)
            painter.drawText(inner.right() - dur_w, no_prog_y, dur_str)

    def _draw_progress_bar(self, painter, rect: QRect, pct: float):
        # Background track
        painter.fillRect(rect, QColor(self._pg_bg))
        # Fill
        fill_w = int(rect.width() * pct)
        if fill_w > 0:
            fill_rect = QRect(rect.x(), rect.y(), fill_w, rect.height())
            painter.fillRect(fill_rect, QColor(self._pg_fill))

    # ── Utilities ───────────────────────────────────────────────────────────

    def _time_label_rect(self, option, index) -> "QRect | None":
        """Returns the hit-testable rect for the time/remaining label."""
        if self._view_mode == "1 per row":
            r = option.rect
            # Right side of the time row, matching _paint_one_per_row layout
            fm_h = 20  # approximate
            y = r.bottom() - 4 - 6 - 4 - fm_h
            return QRect(r.right() - 70, r.y() + y - r.y(), 66, fm_h)
        elif self._view_mode in ("2 per row", "3 per row", "Square"):
            # Approximate overlay height: VPAD(6) + time_row(~16) + 8 + bar(6) + VPAD(6) = ~42px
            r = option.rect
            cover_rect = self._cover_rect(r, index)
            oh = 42
            overlay_rect = QRect(cover_rect.x(), cover_rect.bottom() - oh + 1, cover_rect.width(), oh)
            # Hit zone: right portion of the time row only (total/remaining label), HPAD=3 inset
            HPAD = 3
            VPAD = 6
            BAR_H = 6
            time_h = 16
            bar_y  = overlay_rect.y() + oh - VPAD - BAR_H
            time_y = bar_y - 4 - time_h
            px, bold = FONT_SIZES.get(self._view_mode, {}).get("total", (12, False))
            f = QFont(option.font)
            f.setPixelSize(px)
            f.setBold(bold)
            hit_w = QFontMetrics(f).horizontalAdvance("-00h 00m") + 2
            return QRect(overlay_rect.right() - HPAD - hit_w, time_y, hit_w, time_h)
        elif self._view_mode == "List":
            r      = option.rect
            fm     = option.fontMetrics
            time_w = fm.horizontalAdvance("-00:00:00") + 2
            return QRect(r.right() - 4 - time_w, r.y(), time_w, r.height())
        return None

    def _filterable_field_at(self, path: str, pos: "QPoint") -> Optional[str]:
        """Returns 'author'/'narrator'/'year' if pos hits that field's actual rendered text
        (not its full layout slot) for the given book path in 1-/2-per-row mode, else None.
        This is the field-level hit-test; _field_filter_target_at layers segment resolution
        on top for multi-value author/narrator.

        The rect lookup is mode-scoped (_rect_key), so rects painted under a different view
        mode are unreachable here — a mode switch whose repaint hasn't landed yet reads as
        'no rects for this book' (returns None) rather than hit-testing stale geometry."""
        rects = self._scroll_field_rects.get(self._rect_key(path), {})
        for field in ("author", "narrator", "year"):
            if field not in rects:
                continue
            fx, fy, fw, fh, full_w = rects[field]
            hit_w = min(full_w, fw)
            if fx <= pos.x() < fx + hit_w and fy <= pos.y() < fy + fh:
                return field
        return None

    def _field_filter_target_at(self, book, pos: "QPoint", option=None):
        """Resolve a viewport position to the (field, value) a click would filter on, or None
        if pos is not a click target. Single source of truth for BOTH the click grab
        (editorEvent) and the hand-cursor decision (LibraryPanel.eventFilter / scroll-tick
        refresh) so they can never diverge. For multi-value author/narrator, value is the
        single name under the cursor; a position in the separator gap between names owns no
        segment and returns None (dead zone → default cursor, click falls through to normal
        card selection). year and single-value fields return the whole value.

        List mode routes to _list_author_segment_at (author only; needs `option` for the row's
        rect/font — the grid path reads _scroll_field_rects instead, which List never populates).
        If List is active but no `option` was supplied (e.g. the grid-only scroll-tick refresh),
        return None — that path never targets List rows anyway."""
        if self._view_mode == "List":
            if option is None:
                return None
            return self._list_author_segment_at(book, option, pos)
        field = self._filterable_field_at(book.path, pos)
        if not field:
            return None
        value = getattr(book, field, None)
        if not value:
            return None
        value = str(value)
        if field in ("author", "narrator"):
            # Multi-value: require the point to land on an actual name, not the gap between.
            # (_segment_bounds is empty for single-value, so this only gates multi-value.)
            if self._segment_bounds(value, field):
                seg = self._segment_under_point(book.path, field, value, pos)
                if not seg:
                    return None  # over a separator gap — not a target
                value = seg[0]
        return (field, value)

    def _list_author_segment_at(self, book, option, pos: "QPoint"):
        """List-mode author click hit-test. Returns ('author', name) if pos is over the author's
        drawn text (a single name for multi-value; the whole author for single-value), or None if
        pos misses the author or lands in a separator gap between names (dead zone). Author is
        drawn RIGHT-aligned, so the text's left edge is rect.right - drawn_width, not rect.x.

        Uses _list_author_layout — the SAME geometry the paint uses — evaluated with hovered=True
        (the row IS under the cursor when hit-testing), so the active author rect/string match
        whatever is currently drawn (resting or hover-invaded). Segments are measured in the
        layout's fm_author (the real draw font), not _field_font_metrics' default-family metrics,
        so widths match the pixels exactly."""
        author = book.author or ""
        if not author:
            return None
        lay = self._list_author_layout(option, book, pos, True)
        rect = lay.author_active_rect
        disp = lay.author_active_disp
        fm = lay.fm_author
        # Vertical gate.
        if not (rect.y() <= pos.y() < rect.y() + rect.height()):
            return None
        # Exclusive right edge (drawText right-aligns flush to it); text's true left edge.
        block_right = rect.x() + rect.width()
        drawn_w = fm.horizontalAdvance(disp)
        block_left = block_right - drawn_w
        px = pos.x()

        segs = self._split_field_value(author)
        if len(segs) < 2:
            # Single author — whole field is the target iff pos is over the drawn glyphs.
            if block_left <= px < block_right:
                return ("author", author)
            return None

        # Multi-value: lay segments out left-to-right from the actual (right-aligned) text start,
        # measuring against the ORIGINAL string so separator widths are exact (mirrors
        # _segment_bounds), then clip each to the drawn extent [block_left, block_right) so a name
        # dropped by the ellipsis isn't hittable. Same clip shape as _segment_under_point.
        search_from = 0
        for seg in segs:
            idx = author.find(seg, search_from)
            if idx < 0:
                continue
            start_px = fm.horizontalAdvance(author[:idx])
            width_px = fm.horizontalAdvance(seg)
            search_from = idx + len(seg)
            screen_x = block_left + start_px
            lo = max(screen_x, block_left)
            hi = min(screen_x + width_px, block_right)
            if lo < hi and lo <= px < hi:
                return ("author", seg)
        return None  # separator gap or past the drawn extent — dead zone

    # ── Segment-aware hit-testing for multi-value author/narrator click-to-filter ──
    # Clicking one name in "Feist, Wurts" grabs just that name. The separators (', ' etc.)
    # are dead zones: a click there resolves to no segment, so it is NOT a filter target and
    # falls through to normal card selection (same as clicking blank card space). There is no
    # hover affordance beyond the cursor shape — no underline, no color swap.

    @staticmethod
    def _split_field_value(value: str) -> list:
        """Approximate split of a multi-value author/narrator string into segments.
        Splits on ',', ';', ' and ', ' & ' (word variants case-insensitive), trims each,
        drops empties. No word-boundary precision for names that contain 'and' as a substring
        of a word — accepted approximation."""
        import re
        if not value:
            return []
        parts = re.split(r'\s*,\s*|\s*;\s*|\s+and\s+|\s+&\s+', value, flags=re.IGNORECASE)
        return [p.strip() for p in parts if p.strip()]

    def _field_font_metrics(self, field: str) -> "QFontMetrics":
        """QFontMetrics for a field in the current view mode, matching _set_font's sizing.
        Built without a painter so the hit-test can measure text off the paint cycle."""
        size, bold = FONT_SIZES.get(self._view_mode, {}).get(field, (13, False))
        f = QFont()
        f.setPixelSize(size)
        f.setBold(bold)
        return QFontMetrics(f)

    def _segment_bounds(self, value: str, field: str) -> list:
        """List of (segment_text, start_px, width_px) measured against the ORIGINAL string
        so separator widths are exact — start_px is fm.horizontalAdvance(value[:idx]) at each
        segment's real index in value, not a reconstructed ', '-joined position. Empty list
        if fewer than 2 segments."""
        segs = self._split_field_value(value)
        if len(segs) < 2:
            return []
        fm = self._field_font_metrics(field)
        out = []
        search_from = 0
        for seg in segs:
            idx = value.find(seg, search_from)
            if idx < 0:
                continue
            start_px = fm.horizontalAdvance(value[:idx])
            width_px = fm.horizontalAdvance(seg)
            out.append((seg, start_px, width_px))
            search_from = idx + len(seg)
        return out

    def _segment_under_point(self, book_path: str, field: str, value: str, viewport_pos):
        """Which segment of a multi-value field is under viewport_pos right now, accounting
        for the live scroll offset (0 when at rest / not scrolling) and clipping to the field's
        on-screen slot. Returns (seg_text, seg_start_px_in_value, seg_width_px) or None if the
        field isn't multi-segment or the point misses every visible segment — INCLUDING a point
        in the separator gap between two names, which owns no segment and is therefore a dead
        zone (no filter, cursor stays default). Works whether the marquee is moving or still."""
        rects = self._scroll_field_rects.get(self._rect_key(book_path), {})
        if field not in rects:
            return None
        fx, fy, fw, fh, _ = rects[field]
        # Offset 0 when the field isn't currently scrolling (drawn at its natural x).
        state = self._scroll_state.get((book_path, field))
        offset = int(state[0]) if state is not None else 0
        # Vertical gate: same slot y-band the whole field uses.
        if not (fy <= viewport_pos.y() < fy + fh):
            return None
        px = viewport_pos.x()
        for seg, start_px, width_px in self._segment_bounds(value, field):
            # On-screen span, in viewport coords: field left + scroll offset + segment start.
            screen_x = fx + offset + start_px
            # Clip to the field slot — a segment scrolled past either edge isn't hittable.
            lo = max(screen_x, fx)
            hi = min(screen_x + width_px, fx + fw)
            if lo < hi and lo <= px < hi:
                return (seg, start_px, width_px)
        return None

    def _cover_rect(self, r: QRect, index=None) -> QRect:
        if self._view_mode == "1 per row":
            return QRect(r.x() + 4, r.y() + 4, 100, 151)
        elif self._view_mode == "2 per row":
            # Column-aware left margin — mirrors _paint_two_per_row's _TWO_PER_ROW_LEFT_MARGIN.
            # index is optional only for backward-compatible callers that can't supply it;
            # column 0's margin is used as a fallback (matches pre-column-aware behavior for
            # the common "left column" case) rather than raising, since this rect is only used
            # for a hit-test approximation (_time_label_rect), not paint.
            col = index.row() % 2 if index is not None else 0
            left = self._TWO_PER_ROW_LEFT_MARGIN[col]
            return QRect(r.x() + left, r.y(), 128, 195)
        else:
            # Mirrors _paint_grid_cell's per-mode margin (_GRID_MARGINS).
            left, top, right, bottom = self._GRID_MARGINS.get(self._view_mode, (4, 2, 0, 2))
            return QRect(r.x() + left, r.y() + top, r.width() - left - right, r.height() - top - bottom)

    def cover_cell_size(self) -> Optional[tuple]:
        """Logical (w, h) of the cover RECT drawn for the current view mode — the exact
        target_w/target_h that _draw_cover passes to _get_sized_cover — so the idle
        preloader can pre-scale to the same key. Returns None for modes that draw no cover
        via _get_sized_cover (List).

        Deterministic because the grid view is fixed-width (300px window) with
        setGridSize == sizeHint == ITEM_DIMENSIONS[mode], so option.rect at paint time is
        exactly the mode's cell size — no view stretching. The fixed-size modes (1/2 per
        row) use constant cover rects independent of the cell. Keep this in lockstep with
        _paint_grid_cell's _GRID_MARGINS, _paint_one_per_row (100×151), and
        _paint_two_per_row (128×195, column-aware X position via _TWO_PER_ROW_LEFT_MARGIN but
        a fixed size regardless of column): if any of those cover-rect formulas change, this
        must change with it, or preloaded sized entries will key on a stale size and silently
        never be hit at paint time."""
        mode = self._view_mode
        if mode == "1 per row":
            return (100, 151)
        if mode == "2 per row":
            # Same (w, h) for both columns — only the cover's X POSITION is column-aware
            # (_TWO_PER_ROW_LEFT_MARGIN), not its size, so no index/column is needed here.
            return (128, 195)
        if mode in ("3 per row", "Square"):
            dim = ITEM_DIMENSIONS[mode]
            left, top, right, bottom = self._GRID_MARGINS.get(mode, (4, 2, 0, 2))
            return (dim["w"] - left - right, dim["h"] - top - bottom)
        return None  # List draws no cover via _get_sized_cover

    @staticmethod
    def _fmt(seconds: float) -> str:
        s = int(seconds or 0)
        return f"{s // 3600}:{(s % 3600) // 60:02}:{s % 60:02}"

    @staticmethod
    def _set_font(painter, *, mode: str, field: str):
        size, bold = FONT_SIZES.get(mode, {}).get(field, (13, False))
        f = QFont(painter.font())
        f.setPixelSize(size)
        f.setBold(bold)
        painter.setFont(f)
