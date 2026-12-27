# THEME_ANIM_TODO: BookDetailPanel, _ClickableLabel
import logging
import time
import os
from datetime import datetime, timezone
from enum import Enum, auto
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QTabWidget,
    QPushButton, QScrollArea, QGridLayout, QLineEdit, QCompleter, QToolButton,
    QStackedLayout, QGraphicsOpacityEffect
)
from PySide6.QtCore import Qt, Signal, QStringListModel, QTimer, QEvent, Property, QSize, QRect, QRectF, QPointF, QPropertyAnimation, QEasingCurve, QParallelAnimationGroup, QPoint
from PySide6.QtGui import QColor, QPainter, QFontMetrics, QPixmap, QIcon, QRegularExpressionValidator, QKeyEvent, QPolygonF
from PySide6.QtCore import QRegularExpression
from PySide6.QtWidgets import QApplication

from ..db import parse_year
from ..themes import file_notice_colors
from .cover_loader import to_grayscale
from .stats_panel import _RangeBar
from .flow_layout import FlowLayout
from .tag_manager import TAG_COLORS, MAX_TAG_LENGTH
from .text_context_menu import ContextIconMenu
from .icon_utils import render_logo_placeholder as _render_logo_placeholder, load_themed_icon
from .line_edit_dragfix import DragSafeLineEdit
from .file_notice import FileNotice

logger = logging.getLogger(__name__)


class _MetaActionState(Enum):
    HIDDEN = auto()
    DIRTY = auto()
    LOCKED = auto()
    UNLOCKED = auto()


class _ElidingLineEdit(DragSafeLineEdit):
    """QLineEdit that elides text on the right when read-only.

    Inherits DragSafeLineEdit for the mouse drag-select guard — see line_edit_dragfix.py. That
    defect is Qt-level and hits every text input in the app, so it lives in the shared base
    rather than here; this class adds no mouse handling of its own."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._text_color = QColor()
        # False: an empty field paints nothing at rest (narrator/year), instead of its dim
        # placeholder. The field stays shown either way, so its blank row is still clickable.
        self.placeholder_at_rest = True
        self._width_sample = ""
        # The file-details notice (review/Plan_261224_locked_field_notice.md): at rest, the
        # field can show another version (the file's) in another colour, and can start
        # partway in, with "…" in front, so a difference past the visible part is seen. The
        # field's own text stays Pryme's value throughout: editing always starts from it.
        self._shown_text = None
        self._shown_color = None
        self._shown_start = 0

    def set_shown(self, text=None, color=None, start=0) -> None:
        """At rest, paint ``text`` (None: the field's own) in ``color`` (None: the usual),
        from character ``start`` with "…" in front when it is above 0."""
        if (text, color, start) == (self._shown_text, self._shown_color, self._shown_start):
            return
        self._shown_text, self._shown_color, self._shown_start = text, color, start
        self.update()

    def set_width_sample(self, sample: str) -> None:
        """Fix the field's width to fit ``sample`` in its current font, re-measured
        whenever the font or style changes (the QSS font arrives after construction)."""
        self._width_sample = sample
        self._apply_width_sample()

    def _apply_width_sample(self) -> None:
        if not self._width_sample:
            return
        # +10: the at-rest text inset (3px left, 2px right, see paintEvent), the 1px QSS
        # border each side, and room for the caret after the last character.
        self.setFixedWidth(QFontMetrics(self.font()).horizontalAdvance(self._width_sample) + 10)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self._apply_width_sample()

    @Property(QColor)
    def text_color(self):
        return self._text_color

    @text_color.setter
    def text_color(self, color: QColor):
        self._text_color = color
        palette = self.palette()
        palette.setColor(self.foregroundRole(), color)
        self.setPalette(palette)
        self.update()

    def paintEvent(self, event):
        if not self.isReadOnly():
            super().paintEvent(event)
            return

        painter = QPainter(self)
        # 2 is Qt's hardcoded internal horizontal text margin for QLineEdit.
        rect = self.rect().adjusted(3, 0, -2, 0)
        fm = QFontMetrics(self.font())
        painter.setFont(self.font())
        # An empty field falls back to its placeholder, dimmed — this branch replaces Qt's own
        # painting entirely, so without it an emptied title or author renders as a completely
        # blank row at rest, with nothing to say it is an editable field. (Qt only draws
        # placeholders itself, in the non-read-only branch above.)
        text = self._shown_text if self._shown_text is not None else self.text()
        if text and self._shown_start > 0:
            text = "…" + text[self._shown_start:]
        if text:
            painter.setPen(self._shown_color if self._shown_color is not None
                           else self.palette().text().color())
        else:
            if not self.placeholder_at_rest:
                painter.end()
                return
            text = self.placeholderText()
            colour = QColor(self.palette().text().color())
            colour.setAlphaF(0.45)
            painter.setPen(colour)
        elided = fm.elidedText(text, Qt.TextElideMode.ElideRight, rect.width())
        painter.drawText(rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, elided)
        painter.end()


class _ClickableLabel(QLabel):
    clicked = Signal()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


class _HistoryRowBarContainer(QWidget):
    """Hosts the History-tab row's range bar without a layout, so the bar can be
    nudged 1px down relative to Qt's own AlignVCenter centering — matching where the
    Stats-tab Recent-history row's bar sits relative to its own row's text, measured
    by pixel-scanning real grabs of both tabs (see NOTES.md / this session's
    investigation). History's row is a fixed 27px height with symmetric (2,2)
    top/bottom hbox margins, vs. Stats' unconstrained-height row with a (2,0)
    top/bottom split — the different margin ratio centers the bar 1px higher
    relative to the row's own text than Stats' row does, even though both rows'
    text sits at a consistent position relative to their own row. Nudging only the
    bar (not the shared hbox margins) keeps the text position untouched."""

    _Y_NUDGE = 1

    def __init__(self, bar: '_RangeBar', parent=None):
        super().__init__(parent)
        self._bar = bar
        bar.setParent(self)

    def resizeEvent(self, event):
        h = self._bar.height()
        y = (self.height() - h) // 2 + self._Y_NUDGE
        self._bar.setGeometry(0, y, self.width(), h)
        super().resizeEvent(event)


class _TagChip(QWidget):
    """One tag chip in the Tags tab's FlowLayout grid. Holds its own keyboard-selection
    visual state (a `keyboard_selected` dynamic property, QSS-driven — see themes.py's
    `#tag_chip[keyboard_selected="true"]` rule), mirroring `_HistoryRow.set_keyboard_selected`'s
    shape: the grid has no native Qt focus (chips are plain non-interactive widgets, clicked
    via a `mousePressEvent` monkeypatch, not real QPushButtons), so a keyboard cursor position
    needs an explicit, QSS-visible marker of its own rather than relying on `:focus`. Extracted
    out of `_rebuild_tag_chips`'s previous inline `QWidget()` construction (2026-09-19, tag
    chip keyboard navigation) specifically so this state has somewhere to live."""

    def __init__(self, tag: str, parent=None):
        super().__init__(parent)
        self.tag = tag
        self._keyboard_selected = False
        self.setObjectName("tag_chip")
        self.setAttribute(Qt.WA_StyledBackground, True)

    def set_keyboard_selected(self, selected: bool) -> None:
        if selected == self._keyboard_selected:
            return
        self._keyboard_selected = selected
        self.setProperty("keyboard_selected", "true" if selected else "false")
        self.style().unpolish(self)
        self.style().polish(self)


class _HeaderWidget(QWidget):
    """Book Detail's header. While the file-details notice is there, paints a 2 px bar beside
    each field whose file value differs, in the gap between the cover and the fields
    (review/Plan_261224_locked_field_notice.md): drawn here, outside the fields, so nothing
    moves. Positions are read at paint time, after layout."""

    BAR_WIDTH = 2

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cover = None
        self.bar_fields = []        # field widgets to mark
        self.bar_color = QColor()

    def set_bars(self, fields, color) -> None:
        if list(fields) == self.bar_fields and QColor(color) == self.bar_color:
            return
        self.bar_fields, self.bar_color = list(fields), QColor(color)
        self.update()

    def bar_rects(self) -> list:
        """One rect per marked field: centred in the cover-to-fields gap, the field's height."""
        if self.cover is None:
            return []
        gap_left = self.cover.geometry().x() + self.cover.geometry().width()
        rects = []
        for w in self.bar_fields:
            if not w.isVisibleTo(self):
                continue
            top_left = w.mapTo(self, QPoint(0, 0))
            x = gap_left + (top_left.x() - gap_left - self.BAR_WIDTH) // 2
            rects.append(QRect(x, top_left.y() + 2, self.BAR_WIDTH, w.height() - 4))
        return rects

    def paintEvent(self, event):
        super().paintEvent(event)
        rects = self.bar_rects()
        if not rects:
            return
        p = QPainter(self)
        for r in rects:
            p.fillRect(r, self.bar_color)
        p.end()


class _CoverPlayOverlay(QWidget):
    """Play button over Book Detail's header cover, shown on hover. Offered only in the
    Stats/Tags context for a book that isn't loaded or archived (see set_offered). Disc and
    triangle are painted; only the disc is clickable and shows the hand cursor."""

    clicked = Signal()
    _DISC = 32

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMouseTracking(True)
        self._offered = False
        self._hovered = False
        self._disc_color = QColor(0, 0, 0, 170)
        self._icon_color = QColor("#ffffff")
        self.set_offered(False)

    def set_offered(self, offered: bool) -> None:
        self._offered = offered
        self._hovered = False
        # Not offered: invisible to the mouse, so the cover behaves as before.
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, not offered)
        self.unsetCursor()
        self.update()

    def set_colors(self, disc: QColor, icon: QColor) -> None:
        self._disc_color = disc
        self._icon_color = icon
        self.update()

    def _disc_rect(self) -> QRectF:
        d = self._DISC
        return QRectF((self.width() - d) / 2, (self.height() - d) / 2, d, d)

    def _in_disc(self, pos) -> bool:
        r = self._disc_rect()
        c = r.center()
        dx, dy = pos.x() - c.x(), pos.y() - c.y()
        return dx * dx + dy * dy <= (r.width() / 2) ** 2

    def enterEvent(self, event):
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self.unsetCursor()
        self.update()
        super().leaveEvent(event)

    def mouseMoveEvent(self, event):
        if self._in_disc(event.position()):
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        else:
            self.unsetCursor()
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._in_disc(event.position()):
            event.accept()
            self.clicked.emit()
            return
        event.ignore()

    def paintEvent(self, event):
        if not (self._offered and self._hovered):
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self._disc_rect()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self._disc_color)
        p.drawEllipse(r)
        # A triangle's visual centre sits right of its bounding box's, so nudge it right.
        c = r.center()
        h = r.height() * 0.40
        w = h * 0.87
        x0 = c.x() - w / 2 + w * 0.12
        p.setBrush(self._icon_color)
        p.drawPolygon(QPolygonF([
            QPointF(x0, c.y() - h / 2),
            QPointF(x0, c.y() + h / 2),
            QPointF(x0 + w, c.y()),
        ]))
        p.end()


class BookDetailPanel(QWidget):
    close_requested = Signal()
    history_deleted = Signal()
    metadata_saved = Signal(int, str, str, str, object)  # book_id, title, author, narrator, year (int|None)
    tags_changed = Signal()
    active_cover_changed = Signal(str, str)  # (book_path, cover_path)
    book_removed = Signal()
    tag_filter_requested = Signal(str)
    open_tag_manager_requested = Signal()
    cover_error = Signal(str)  # a cover-add failed (too large, unreadable, save/DB failure)
    audio_settings_changed = Signal()  # this book's EQ/balance mode or values changed (EQ tab)
    play_requested = Signal(str)  # play overlay clicked — book_path
    # The file-details notice: "Use file's" (book_path, {field: value}) and "Keep mine".

    def __init__(self, db, config, parent=None):
        super().__init__(parent)
        self.db = db
        self.config = config
        self._book_path: str | None = None
        self._book_data: dict = {}
        self._theme: dict = {}
        self._locks: dict = {'title': False, 'author': False, 'narrator': False, 'year': False}
        self._duration_show_adjusted: bool = False
        self._editing: bool = False
        self._reread_during_edit = False        # a re-read came in during this edit
        self._edit_file_values = {}             # the file values when the edit began
        self._is_archived: bool = False
        self._is_excluded: bool = False  # drives the ghost icon specifically
        self._is_missing: bool = False   # drives the gravestone icon (is_missing OR is_deleted)
        self._confirming_remove: bool = False
        self._remove_cancel_timer: QTimer | None = None
        self._delete_history_cancel_timer: QTimer | None = None
        self._is_finished: bool = False
        self._confirming_finished: bool = False
        self._finished_cancel_timer: QTimer | None = None
        self._context: str = ""
        self._active_search_text: str = ""
        self._tag_display_tags: list = []
        self._meta_state: _MetaActionState = _MetaActionState.HIDDEN
        self._pre_edit_meta_state: _MetaActionState | None = None
        self._unlock_timer: QTimer | None = None
        self._confirming_history_row: '_HistoryRow | None' = None
        # Keyboard-navigated "current" row in the History tab (-1 = none). Independent of
        # _confirming_history_row (which row is armed) — a row can be keyboard-selected
        # without being armed, same as mouse hover without a click. Reset in hideEvent,
        # _on_tab_changed (leaving History), _populate_history (full rebuild), and clamped in
        # _on_history_delete_confirmed (single-row delete) — no single existing choke point
        # covers all four cases, so each needs its own reset line.
        self._history_selected_index: int = -1
        # Keyboard-navigated "current" chip in the Tags tab's tag grid (-1 = none), same
        # shape as _history_selected_index above. Reset in _rebuild_tag_chips (full rebuild
        # invalidates any index into the old chip list) and hideEvent/_on_tab_changed
        # (leaving the tab/closing the panel) — mirrors every _history_selected_index reset
        # site 1:1, added 2026-09-19 for tag chip keyboard navigation.
        self._tag_chip_selected_index: int = -1
        # Whether "Tag management" is the current keyboard-cursor target, one boundary step
        # past the chip grid (Right/Down off the last chip — see _tag_chip_key_event).
        # Deliberately NOT real Qt focus: BookDetailPanel.keyPressEvent only fires while the
        # PANEL ITSELF holds real focus (this class doesn't use Qt's native per-widget
        # focus/Tab order at all — see that method's own docstring), so granting the button
        # real focus would silently stop this method from ever running again, making the
        # Up/Left-returns-to-grid path unreachable. Same "virtual cursor position, no real
        # focus" shape as _tag_chip_selected_index/_history_selected_index — a third state
        # this tab's keyboard cursor can be in, alongside "no chip selected" (-1) and "chip N
        # selected" (0..n-1).
        self._tag_manager_kbd_selected: bool = False
        self.setObjectName("book_detail_panel")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self._assets_dir = os.path.normpath(
            os.path.join(os.path.dirname(__file__), "..", "assets")
        )
        self._build_ui()
        self._ctx_menu = ContextIconMenu(self)
        self._tag_suggest_timer = QTimer(self)
        self._tag_suggest_timer.setSingleShot(True)
        self._tag_suggest_timer.setInterval(200)
        self._tag_suggest_timer.timeout.connect(self._do_tag_suggestions)
        # Set True for the single textChanged call caused by the completer's own arrow-key
        # inline preview, so _on_tag_input_changed can skip it — see _on_tag_completer_highlighted.
        self._tag_input_change_from_completer = False

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = _HeaderWidget()
        header.setObjectName("book_detail_header")
        self._header = header
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(10, 10, 10, 4)
        header_layout.setSpacing(12)

        self._cover_label = QLabel()
        self._cover_label.setFixedWidth(80)
        self._cover_label.setMaximumHeight(120)
        self._cover_label.setScaledContents(False)
        # AlignTop is load-bearing, not cosmetic (added 2026-09-26). _apply_cover sets a NEW
        # setFixedHeight(scaled.height()) every load_book, per-book, based on that book's own
        # cover's real aspect ratio — a cover shorter than 120px pins the label to a shorter
        # height than the header row's other content may require. Without an explicit alignment,
        # QHBoxLayout distributes any leftover cross-axis space itself, and WHICH way it
        # distributes it can differ between the layout pass that runs synchronously inside
        # _apply_cover/load_book and Qt's own later deferred layout pass (confirmed live: a
        # geometry probe showed the cover at (10,10) through the end of load_book, then moving to
        # (10,16) on the very next event-loop tick, for a book with a 108px-tall cover — a real,
        # user-visible pop right after open, not a rendering artifact). Root-caused live
        # 2026-09-26 after Pryme reported "6px down" and correctly rejected an initial dead-end
        # theory blaming the duration label's visibility (that label was confirmed hidden at
        # EVERY sample in the geometry trace — the correlation with duration state was
        # coincidental, not causal; see NOTES.md). AlignTop pins the cover to the row's top
        # unconditionally, removing the redistribution Qt would otherwise do on ANY later pass —
        # this is the general fix, not a one-off nudge for this specific book's aspect ratio.
        header_layout.addWidget(self._cover_label, 0, Qt.AlignmentFlag.AlignTop)
        header.cover = self._cover_label
        self._play_overlay = _CoverPlayOverlay(self._cover_label)
        self._play_overlay.clicked.connect(self._on_play_clicked)
        self._play_offered = False

        meta_block = QVBoxLayout()
        meta_block.setSpacing(2)

        def make_field(obj_name, placeholder=''):
            edit = _ElidingLineEdit()
            edit.setObjectName(obj_name)
            edit.setPlaceholderText(placeholder)
            edit.setMaxLength(300)
            edit.setFrame(False)
            edit.setReadOnly(True)
            edit.setCursor(Qt.CursorShape.IBeamCursor)
            edit.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            edit.textChanged.connect(self._check_dirty)
            edit.returnPressed.connect(self._on_inline_save)
            return edit

        # All four carry a placeholder. Title and author had none — the assumption being that a
        # book always has both — but they can be emptied from this very panel, leaving two blank
        # unlabelled rows with no hint that they are editable at all (narrator and year still
        # showed theirs). Recovering meant unlocking and rescanning, or knowing to click/Tab into
        # invisible fields.
        self._title_label    = make_field("book_detail_title",    placeholder="Title")
        self._author_label   = make_field("book_detail_author",   placeholder="Author")
        self._narrator_label = make_field("book_detail_narrator", placeholder="Narrator")
        self._year_label     = make_field("book_detail_year",     placeholder="Year")

        for _meta_field in (self._title_label, self._author_label, self._narrator_label, self._year_label):
            _meta_field.customContextMenuRequested.connect(
                lambda pos, f=_meta_field: self._ctx_menu.show_for(f, f.mapToGlobal(pos))
            )
        # Up to 4 digits, optional leading minus (negative years are deliberate — books written
        # before year 0). The digit cap is real validation, not cosmetic: without it the field
        # accepted any length, and a pasted 5+ digit value was written straight through
        # _commit_inline_save and db.update_book_metadata into books.year, where it persisted
        # across restarts and produced a "<14451>14451" year-range filter on any year-click for
        # that book (2026-07-30, see NOTES.md). _commit_inline_save re-checks the range, so a
        # paste that bypasses the validator still cannot commit.
        self._year_label.setValidator(
            QRegularExpressionValidator(QRegularExpression(r'^-?\d{0,4}$'))
        )
        # The validator caps the year at "-" plus 4 digits, so the field (and its click/hover
        # area) is sized to that rather than spanning the row like the free-text fields.
        # Open Sans Condensed's digits are all one width, so "0" stands in for any of them.
        self._year_label.set_width_sample("-0000")
        for _f in (self._narrator_label, self._year_label):
            # Always shown, blank when empty at rest: a hidden widget gets no clicks, so an
            # empty narrator/year used to be reachable only by clicking another field first.
            _f.placeholder_at_rest = False
            _sp = _f.sizePolicy()
            _sp.setRetainSizeWhenHidden(True)
            _f.setSizePolicy(_sp)

        self._duration_label = _ClickableLabel()
        self._duration_label.setCursor(Qt.CursorShape.PointingHandCursor)
        self._duration_label.clicked.connect(self._toggle_duration)
        self._duration_label.setContentsMargins(3, 0, 0, 0)
        # Same fix, same reason, as _narrator_label/_year_label just above (see that block's own
        # setRetainSizeWhenHidden comment): a book with a genuinely missing duration hides this
        # label via _update_duration_label, and without this policy the whole dur_save_row
        # (a QHBoxLayout with no visible children in that case — _confirm_remove_label is ALSO
        # normally hidden) collapses to zero height, shrinking meta_block's total height and
        # pulling every row below the header (the tab bar) up with it. Confirmed live 2026-09-26:
        # Pryme reported the tab row sitting 12px higher for a durationless book than for every
        # other book, and inserting a fake non-zero duration for the SAME book (temporarily, via
        # direct DB edit, reverted after) immediately restored the tabs to their correct position
        # — isolating the cause to this label's hidden-vs-shown height, not anything cover- or
        # duration-content-related. See NOTES.md for the full trace, including the AlignTop cover
        # fix this was found alongside (a separate defect, same investigation).
        _dur_sp = self._duration_label.sizePolicy()
        _dur_sp.setRetainSizeWhenHidden(True)
        self._duration_label.setSizePolicy(_dur_sp)

        self._confirm_remove_label = _ClickableLabel("Confirm to exclude from the library")
        self._confirm_remove_label.setObjectName("book_detail_confirm_remove")
        self._confirm_remove_label.setCursor(Qt.CursorShape.PointingHandCursor)
        self._confirm_remove_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._confirm_remove_label.clicked.connect(self._on_confirm_remove)
        self._confirm_remove_label.setWordWrap(False)

        self._remove_btn = QToolButton()
        self._remove_btn.setObjectName("remove_book_btn")
        self._remove_btn.setToolTip("")
        self._remove_btn.setFixedSize(24, 24)
        self._remove_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._remove_btn.clicked.connect(self._on_remove_clicked)
        self._remove_btn.installEventFilter(self)
        self._remove_btn.setStyleSheet("QToolButton { background: transparent; border: none; margin-right: -3px; padding-right: -3px;}")

        self._meta_action_btn = QToolButton()
        self._meta_action_btn.setObjectName("metadata_action_btn")
        self._meta_action_btn.setFixedSize(24, 24)
        _meta_btn_sp = self._meta_action_btn.sizePolicy()
        _meta_btn_sp.setRetainSizeWhenHidden(True)
        self._meta_action_btn.setSizePolicy(_meta_btn_sp)
        self._meta_action_btn.setVisible(False)
        self._meta_action_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._meta_action_btn.clicked.connect(self._on_meta_action_clicked)
        self._meta_action_btn.installEventFilter(self)
        self._meta_action_btn.setStyleSheet("QToolButton { background: transparent; border: none; margin-right: -4px; padding-right: -4px; margin-bottom: -4px; padding-bottom: -4px;}")

        # Finished status icon doubles as the mark/unmark control. At rest it shows
        # the check only when finished; on hover (handled in eventFilter) it reveals
        # a dimmed check even when NOT finished, so the empty slot becomes a
        # discoverable affordance. Click → confirm over the narrator label (mirrors
        # the remove-confirm-over-duration pattern). Always visible so hover fires;
        # _update_finished_icon controls whether a glyph is painted at rest.
        self._finished_label = _ClickableLabel()
        self._finished_label.setObjectName("book_detail_finished_icon")
        self._finished_label.setFixedSize(16, 24)
        self._finished_label.setCursor(Qt.CursorShape.PointingHandCursor)
        self._finished_label.clicked.connect(self._on_finished_clicked)
        self._finished_label.installEventFilter(self)

        self._confirm_finished_label = _ClickableLabel("")
        self._confirm_finished_label.setObjectName("book_detail_confirm_finished")
        self._confirm_finished_label.setCursor(Qt.CursorShape.PointingHandCursor)
        self._confirm_finished_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._confirm_finished_label.clicked.connect(self._on_confirm_finished)
        # Wrap in a container with a left stretch so the label sits right-aligned at
        # content width — matching _confirm_remove_label's layout in dur_save_row.
        self._confirm_finished_container = QWidget()
        self._confirm_finished_container.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
        _cfc_layout = QHBoxLayout(self._confirm_finished_container)
        _cfc_layout.setContentsMargins(0, 0, 0, 0)
        _cfc_layout.setSpacing(0)
        _cfc_layout.addStretch()
        # AlignVCenter keeps the label at its own height. Without it the label stretched to
        # the narrator row's (taller, a line edit's) height and its border boxed 2px taller
        # than _confirm_remove_label's.
        _cfc_layout.addWidget(self._confirm_finished_label, 0, Qt.AlignmentFlag.AlignVCenter)

        # Stacked (not side-by-side) so _confirm_remove_label owns the FULL row width when
        # shown, rather than sharing it with _duration_label's reserved (retain-size-when-
        # hidden) width — the latter shape clipped the confirm text, worse the longer the
        # duration string was, since _duration_label still claimed its own natural width even
        # while hidden. Mirrors the narrator/finished-confirm QStackedLayout above.
        dur_save_row = QStackedLayout()
        dur_save_row.setContentsMargins(0, 0, 0, 0)
        dur_save_row.setStackingMode(QStackedLayout.StackingMode.StackOne)
        dur_save_row.addWidget(self._duration_label)
        dur_save_row.addWidget(self._confirm_remove_label)
        dur_save_row.setCurrentWidget(self._duration_label)
        self._dur_save_stack = dur_save_row

        # Narrator slot: a QStackedLayout so the narrator and the finished-confirm
        # label each own the FULL row width when current (an HBox split made the
        # narrator elide at rest). The confirm shows in the narrator's place during
        # a mark/unmark confirm — mirrors the remove-confirm-over-duration intent,
        # but stacked (not side-by-side) so neither steals the other's width.
        self._narrator_stack = QStackedLayout()
        self._narrator_stack.setContentsMargins(0, 0, 0, 0)
        self._narrator_stack.setStackingMode(QStackedLayout.StackingMode.StackOne)
        self._narrator_stack.addWidget(self._narrator_label)
        self._narrator_stack.addWidget(self._confirm_finished_container)
        self._narrator_stack.setCurrentWidget(self._narrator_label)

        meta_block.addWidget(self._title_label)
        meta_block.addWidget(self._author_label)
        meta_block.addLayout(self._narrator_stack)
        meta_block.addWidget(self._year_label, 0, Qt.AlignmentFlag.AlignLeft)
        meta_block.addLayout(dur_save_row)
        meta_block.addStretch()

        # Make fields clickable to enter edit mode
        for field in (self._title_label, self._author_label,
                      self._narrator_label, self._year_label):
            field.mousePressEvent = lambda e, f=field: self._on_field_click(e, f)

        header_layout.addLayout(meta_block, stretch=1)

        # Right column: close button + meta button at top, trash at bottom
        right_col = QVBoxLayout()
        right_col.setSpacing(4)
        right_col.setContentsMargins(0, 0, 0, 0)

        self._close_btn = QPushButton("✕")
        self._close_btn.setObjectName("book_detail_close_btn")
        self._close_btn.setFixedSize(15, 15)
        self._close_btn.clicked.connect(self._on_close_clicked)
        right_col.addWidget(self._close_btn, alignment=Qt.AlignmentFlag.AlignRight)
        right_col.addWidget(self._meta_action_btn, alignment=Qt.AlignmentFlag.AlignRight)
        right_col.addWidget(self._finished_label, alignment=Qt.AlignmentFlag.AlignRight)

        # Independent of _ghost_label/_is_archived: a book can be BOTH
        # is_excluded AND is_missing at once (trashed an already-missing
        # book, or trashed before discovery — see CLAUDE.md's "accepted
        # edge case" note), so this is a second, separate icon rather than
        # a replacement for the ghost. Sits right after _finished_label, in
        # the row that visually lines up with the year field in meta_block.
        self._missing_label = QLabel()
        self._missing_label.setFixedSize(16,18)
        self._missing_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._missing_label.setContentsMargins(0, 0, 0, -1)
        self._missing_label.hide()
        right_col.addWidget(self._missing_label, alignment=Qt.AlignmentFlag.AlignRight)

        self._ghost_label = QLabel()
        self._ghost_label.setFixedSize(self._remove_btn.size())
        self._ghost_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._ghost_label.setContentsMargins(8, -2, 0, 0)
        self._ghost_label.hide()

        right_col.addStretch()
        right_col.addWidget(self._remove_btn, alignment=Qt.AlignmentFlag.AlignRight)
        right_col.addWidget(self._ghost_label, alignment=Qt.AlignmentFlag.AlignRight)
        header_layout.addLayout(right_col)

        layout.addWidget(header)

        self._tag_display_label = QLabel()
        self._tag_display_label.setObjectName("tag_display_chip")
        self._tag_display_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._tag_display_label.setWordWrap(True)
        self._tag_display_label.setContentsMargins(8, 2, 8, 2)
        self._tag_display_label.setFixedHeight(38)  # two tag lines reserved always
        self._tag_display_label.setOpenExternalLinks(False)
        self._tag_display_label.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self._tag_display_label.linkActivated.connect(self._on_tag_display_link_activated)
        # The tag strip and the file-details notice (review/Plan_261224_locked_field_notice.md)
        # share one slot: a stacked layout in StackAll mode gives both the slot's whole rect,
        # shown or hidden, so they can cross-fade in one place. Not a notice following the
        # strip's Move/Resize events: Qt holds those back while a widget is hidden, and the
        # strip is hidden whenever a notice waits, which left the notice at (0, 0) over the
        # title on the first opening after launch (2026-12-24).
        self._tag_slot = QWidget()
        self._tag_slot.setFixedHeight(38)
        self._tag_slot_layout = QStackedLayout(self._tag_slot)
        self._tag_slot_layout.setContentsMargins(0, 0, 0, 0)
        self._tag_slot_layout.setStackingMode(QStackedLayout.StackingMode.StackAll)
        self._file_notice = FileNotice()
        self._tag_slot_layout.addWidget(self._tag_display_label)
        self._tag_slot_layout.addWidget(self._file_notice)
        self._tag_slot_layout.setCurrentWidget(self._tag_display_label)
        self._tag_display_label.show()
        self._file_notice.hide()
        self._file_notice.toggle_clicked.connect(self._on_file_notice_toggle)
        self._file_notice.use_clicked.connect(self._on_file_notice_use)
        self._file_notice.keep_clicked.connect(self._on_file_notice_keep)
        layout.addWidget(self._tag_slot)
        # Where a book's notice comes from: a callable(book_path) -> {field: the file's
        # value}, by default the database's tag_notice bits and file_* values.
        self.file_details_provider = getattr(self.db, 'get_file_notice', None)
        self._file_values = {}          # field -> the file's value, for the notice's fields
        self._notice_on = False
        self._last_save_at = float('-inf')    # time.monotonic() of the last inline save
        self._file_shown = False        # the header shows the file's version
        self._comparing = False         # "Show file's" has been clicked since the notice came
        self._notice_fade = None

        # "+N more" when tags overflow the two-line strip. A SEPARATE widget, not part of
        # _tag_display_label's own rich text — rendering it inline (as a trailing <a> in the
        # same wrapped block) put it directly adjacent to the last tag with no visual break,
        # and it inherited the tags' own accent color, so it read as just another tag rather
        # than as a distinct "there's more" affordance. Pinned to the strip's own bottom-right
        # corner via absolute geometry (same pattern as _delete_history_confirm_label /
        # _position_delete_history_confirm — floats above sibling content, position recomputed
        # on demand rather than carried in a layout) so it's always at the true right edge
        # regardless of how the tag text wraps.
        self._tag_more_label = _ClickableLabel()
        self._tag_more_label.setObjectName("tag_display_more")
        self._tag_more_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom)
        self._tag_more_label.setCursor(Qt.CursorShape.PointingHandCursor)
        # No QSS rule targets #tag_display_more (only #tag_display_chip has one), so without
        # an explicit font this fell back to the default system font — much larger than the
        # tag strip's 12px, confirmed live (2026-08-13). Match tag_display_chip's size
        # directly rather than adding a QSS rule, since color is already set per-rebuild via
        # inline stylesheet below (it depends on the live theme, not a static QSS color).
        _more_font = self._tag_more_label.font()
        _more_font.setPixelSize(12)
        self._tag_more_label.setFont(_more_font)
        self._tag_more_label.clicked.connect(self._on_tag_more_clicked)
        self._tag_more_label.setParent(self)
        self._tag_more_label.hide()

        from .cover_panel import CoverPanel
        self._cover_panel = CoverPanel(db=self.db, parent=self)
        self._cover_panel.active_cover_changed.connect(self._on_cover_panel_changed)
        self._cover_panel.active_cover_changed.connect(self._refresh_header_cover)
        self._cover_panel.cover_error.connect(self.cover_error.emit)

        from .audio_controls import BookEqualizerTab
        self._eq_tab = BookEqualizerTab(config=self.config, parent=self)
        self._eq_tab.audio_settings_changed.connect(self.audio_settings_changed.emit)

        self.tabs = QTabWidget()
        self.tabs.setObjectName("stats_tabs")
        self.tabs.addTab(self._build_stats_tab(), "Stats")
        self.tabs.addTab(self._build_history_tab(), "History")
        self.tabs.addTab(self._build_metadata_tab(), "Tags")
        self.tabs.addTab(self._cover_panel, "Cover")
        self.tabs.addTab(self._eq_tab, "EQ")
        self.tabs.currentChanged.connect(self._on_tab_changed)
        # 3px fixed push (confirmed live via tools/history_tab_geometry_probe.py, 2026-08-12):
        # the History tab's row list viewport is 273px against a fixed 27px row height —
        # 273 % 27 = 3, so whichever row sits at the scroll boundary always renders with a 3px
        # sliver clipped off. self.tabs is the sole stretch=1 participant in this fixed-532px
        # panel, so shrinking it by 3px here shrinks every tab page's content area by the same
        # 3px — which, for History specifically, cascades into _history_scroll (also stretch=1
        # within its own tab page) and makes its viewport an exact 270 = 10*27. Same idiom as
        # library.py's flat top-push constants for 2-per-row/3-per-row (eyeballed/derived once,
        # not recomputed live) — see CLAUDE.md. Affects all four tabs' content start position
        # equally (deliberate); "Delete listening history" is unaffected since it's a
        # fixed-height sibling below History's own stretch=1 scroll area.
        layout.addSpacing(3)
        layout.addWidget(self.tabs, stretch=1)

        self._update_remove_btn_icon()

    def _build_stats_tab(self) -> QWidget:
        widget = QWidget()
        outer = QVBoxLayout(widget)
        outer.setContentsMargins(10, 10, 10, 20)
        outer.setSpacing(12)

        from PySide6.QtGui import QColor
        grid_widget = QWidget()
        grid = QGridLayout(grid_widget)
        self._stats_outer_layout = outer
        self._stats_grid_layout = grid
        self._stats_grid_widget = grid_widget
        grid.setContentsMargins(0, 4, 0, 0)
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(6)

        # Row 0: Furthest position | [bar+pct in one hbox, spanning cols 1-2]
        #
        # Bar and pct label share a single QHBoxLayout instead of occupying separate
        # grid columns — the same mechanism _RecentHistoryWidget._make_row already
        # uses for the Recent-history rows below. A grid-column approach (bar in
        # col 1, pct in col 2, separated by the grid's own 16px horizontalSpacing)
        # was tried and reverted: extending the bar into that fixed inter-column gap
        # required either a child widget painting past its own parent's bounds
        # (silently clipped — WA_PaintUnclipped turned out to be a documented no-op
        # for ordinary widgets, not a fix) or resizing the container itself (which
        # fed back into the grid's column-width computation and moved the pct label
        # the wrong way). An hbox has no such fixed inter-item gap to fight.
        #
        # The bar's width (158) and the bar-to-pct spacing (14) were both set to
        # exact pixel values measured live against the running app — the bar's
        # right edge matching the History-tab row's bar right edge, the pct label's
        # position matching the History-tab row's pct label position. Do not
        # "simplify" either back to a stretch/auto-derived value without
        # re-measuring live; see CLAUDE.md "user sees the rendered pixels" rule.
        fp_key = QLabel("Furthest position")
        fp_key.setObjectName("stats_key_label")
        self._furthest_pct_label = QLabel("")
        self._furthest_pct_label.setObjectName("stats_value_label")
        # Matches the "below" pct labels exactly: AlignRight within a fixed-width
        # box, so the text always sits flush against the box's right edge regardless
        # of digit count ("0%" vs "100%"). Without this the label was AlignLeft in
        # an auto-sized box, so narrower text (e.g. "0%", "5%") landed further left
        # than wider text ("28%") even though the box itself was positioned
        # correctly — no amount of spacing before the box could fix a text-alignment
        # problem inside it. Confirmed live across three different books with
        # different pct widths, 2026-08-13.
        self._furthest_pct_label.setFixedWidth(32)
        self._furthest_pct_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        fp_row = QHBoxLayout()
        fp_row.setContentsMargins(0, 0, 0, 0)
        fp_row.setSpacing(0)
        self._furthest_bar = _RangeBar(0, 0, 1, QColor("#888"), QColor("#333"))
        self._furthest_bar.setFixedHeight(6)
        self._furthest_bar.setFixedWidth(158)
        fp_row.addWidget(self._furthest_bar, stretch=1)
        fp_row.addSpacing(13)
        fp_row.addWidget(self._furthest_pct_label)
        fp_row_container = QWidget()
        fp_row_container.setLayout(fp_row)

        grid.addWidget(fp_key,           0, 0, Qt.AlignmentFlag.AlignLeft)
        grid.addWidget(fp_row_container, 0, 1, 1, 2)

        # Grid row per entry. Not every row shows at once — _refresh_stats hides rows that
        # don't apply (see _set_stat_row_visible), and a QGridLayout row whose widgets are
        # all hidden collapses together with its spacing, so visible rows stay evenly
        # pitched. "Added" (row 5) and "Added · Started" (row 7) are the same fact shown
        # two ways: alone before Started for an unfinished book, merged with Started for a
        # finished one, which keeps the finished layout one row shorter.
        # _stat_labels keeps its original 0-5 order (Remaining..Finished); the two Added
        # rows are separate attributes so those indices stay valid.
        stat_rows = [
            ("Remaining",       "—", 1),
            ("Total listened",  "—", 2),
            ("Sessions",        "—", 3),
            ("Last session",    "—", 4),
            ("Started",         "—", 6),
            ("Finished",        "—", 8),
            ("Added",           "—", 5),
            ("Added · Started", "—", 7),
        ]

        self._stat_labels = []
        self._stat_keys = []
        for key, default, row in stat_rows:
            k = QLabel(key)
            k.setObjectName("stats_key_label")
            v = QLabel(default)
            v.setObjectName("stats_value_label")
            grid.addWidget(k, row, 0, Qt.AlignmentFlag.AlignLeft)
            grid.addWidget(v, row, 1, 1, 2, Qt.AlignmentFlag.AlignLeft)
            self._stat_labels.append(v)
            self._stat_keys.append(k)
        self._added_label = self._stat_labels.pop(6)
        self._added_started_label = self._stat_labels.pop(6)
        self._added_key = self._stat_keys.pop(6)
        self._added_started_key = self._stat_keys.pop(6)

        grid.setColumnStretch(1, 1)
        # stretch=1 (was 0): grid_widget previously sized to its own sizeHint, which
        # is dictated by whichever row's content is widest (e.g. "Remaining"'s
        # "6h 54m at 1.75x" text) — capping column 1's real width at that content's
        # width regardless of what row 0's bar+spacing tried to claim. Confirmed
        # live: adding more spacing before the furthest-position pct label hit a
        # hard wall at 13px no matter how much was requested, because there was no
        # extra width left for column 1 to grow into. Stretching grid_widget to the
        # tab's actual width removes that cap. Reported/fixed 2026-08-13.
        outer.addWidget(grid_widget, 1, Qt.AlignmentFlag.AlignTop)
        outer.addStretch(1)

        self._history_header = QLabel("Recent history")
        self._history_header.setObjectName("stats_history_header")
        self._history_header.setIndent(0)

        self._session_list = _RecentHistoryWidget(self._history_header)
        outer.addWidget(self._session_list, 0, Qt.AlignmentFlag.AlignTop)

        return widget

    def _build_history_tab(self) -> QWidget:
        widget = QWidget()
        outer = QVBoxLayout(widget)
        outer.setContentsMargins(0, 9, 0, 10)
        outer.setSpacing(9)

        # Scroll area fills all available space; container sized to content so rows never stretch.
        self._history_scroll = _HistoryScrollArea()
        self._history_scroll.setWidgetResizable(True)
        self._history_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._history_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._history_scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        # QScrollArea's default focusPolicy is StrongFocus (confirmed: viewport() is NoFocus
        # by default, but the QScrollArea itself is not). Clicking _trash_btn (now NoFocus,
        # see _HistoryRow.__init__) makes Qt fall through the ancestor chain for the next
        # focusable widget on release — with nothing else in that chain accepting focus,
        # it landed HERE, silently stealing focus from BookDetailPanel. Once that happened,
        # BookDetailPanel.keyPressEvent was never reached again (confirmed via a
        # [HISTORY-KEY-TRACE] logger.warning: it fired for every key before arming a
        # confirmation via mouse click, then never fired again for the rest of the live
        # session — while the rest of the app kept running normally in the log). Arrow keys
        # then went straight to QAbstractScrollArea's own native handling instead, which
        # scrolls by an unaligned amount, reproducing the pre-fix partial-row clipping.
        # Reported live, 2026-08-12.
        self._history_scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        self._history_container = QWidget()
        self._history_layout = QVBoxLayout(self._history_container)
        self._history_layout.setContentsMargins(0, 0, 0, 0)
        self._history_layout.setSpacing(0)  # spacing handled per-row via _HistoryRow margins
        # Without AlignTop, QVBoxLayout distributes any slack between the
        # container's fixed height and the rows' summed height across the
        # rows themselves (visible as unrelated rows shifting) whenever the
        # two go out of sync mid-animation — see _on_history_delete_confirmed.
        self._history_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self._history_scroll.setWidget(self._history_container)
        self._history_rows: list = []

        outer.addWidget(self._history_scroll, stretch=1)

        self._delete_history_btn = QPushButton("Delete listening history")
        self._delete_history_btn.setObjectName("stats_reset_btn")
        self._delete_history_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._delete_history_btn.clicked.connect(self._on_delete_book_stats)
        btn_wrapper = QWidget()
        btn_wrapper_layout = QVBoxLayout(btn_wrapper)
        btn_wrapper_layout.setContentsMargins(10, 0, 10, 0)
        btn_wrapper_layout.setSpacing(0)
        btn_wrapper_layout.addWidget(self._delete_history_btn)
        outer.addWidget(btn_wrapper)

        # Confirm label floats absolutely above the button — not in the flow layout,
        # so it never causes the button to shift position.
        self._delete_history_confirm_label = _ClickableLabel("Confirm to delete all history for this book")
        self._delete_history_confirm_label.setObjectName("book_detail_confirm_remove")
        self._delete_history_confirm_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._delete_history_confirm_label.setCursor(Qt.CursorShape.PointingHandCursor)
        self._delete_history_confirm_label.setFixedHeight(28)
        self._delete_history_confirm_label.clicked.connect(self._on_delete_book_stats_confirmed)
        self._delete_history_confirm_label.setParent(widget)
        self._delete_history_confirm_label.hide()
        self._delete_history_tab_widget = widget  # for resizeEvent positioning

        return widget

    def _build_metadata_tab(self) -> QWidget:
        widget = QWidget()
        outer = QVBoxLayout(widget)
        outer.setContentsMargins(10, 10, 10, 10)
        outer.setSpacing(8)


        self._tag_chip_container = QWidget()
        self._tag_chip_layout = FlowLayout(self._tag_chip_container, h_spacing=8, v_spacing=8)
        self._tag_chip_layout.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self._tag_chip_container)

        self._tag_input_widget = QWidget()
        tag_input_row = QHBoxLayout(self._tag_input_widget)
        tag_input_row.setContentsMargins(0, 0, 0, 0)
        tag_input_row.setSpacing(6)
        self._tag_input = DragSafeLineEdit()
        self._tag_input.setObjectName("tag_add_field")
        self._tag_input.setPlaceholderText("Add tag…")
        self._tag_input.setMaxLength(MAX_TAG_LENGTH)
        self._tag_input.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._tag_input.customContextMenuRequested.connect(
            lambda pos: self._ctx_menu.show_for(self._tag_input, self._tag_input.mapToGlobal(pos))
        )
        self._tag_input.returnPressed.connect(self._on_tag_return_pressed)

        self._tag_completer_model = QStringListModel()
        self._tag_completer = QCompleter(self._tag_completer_model, self._tag_input)
        self._tag_completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self._tag_completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self._tag_completer.activated.connect(self._on_tag_completer_activated)
        # Arrow-key navigation through the popup writes the highlighted completion's text
        # into the field as an inline preview (standard QCompleter behavior) — this fires
        # BEFORE textChanged for that same keypress, so _on_tag_input_changed can tell "the
        # completer just wrote this" apart from "the user actually typed this." See
        # _on_tag_input_changed's own docstring for why this distinction matters.
        self._tag_completer.highlighted.connect(self._on_tag_completer_highlighted)
        self._tag_input.setCompleter(self._tag_completer)
        self._tag_input.textChanged.connect(self._on_tag_input_changed)
        self._style_completer_popup()

        add_tag_btn = QPushButton("+")
        add_tag_btn.setObjectName("tag_add_btn")
        add_tag_btn.setFixedSize(32, 32)
        add_tag_btn.clicked.connect(self._on_add_tag)

        tag_input_row.addWidget(self._tag_input)
        tag_input_row.addWidget(add_tag_btn)
        outer.addWidget(self._tag_input_widget)

        # Global-tag-cap message (2026-10-02) — separate from the field's existing red-border
        # flash (_on_add_tag's generic rejection feedback, still fires for every rejection
        # reason including this one). Persists for as long as the cap is actually hit, unlike
        # the flash: cleared only in load_book (next open) or on close, never mid-slide — see
        # _set_tag_cap_message's own docstring for why this needs its own flag rather than just
        # checking label visibility.
        self._tag_cap_message = QLabel("50 tag limit reached. Delete a tag to add a new one.")
        self._tag_cap_message.setObjectName("tag_cap_message")
        self._tag_cap_message.setWordWrap(True)
        self._tag_cap_message.hide()
        outer.addWidget(self._tag_cap_message)
        self._tag_cap_message_showing = False

        outer.addStretch()

        self._tag_manager_btn = QPushButton("Tag management")
        self._tag_manager_btn.setObjectName("tag_manager_nav_btn")
        self._tag_manager_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._tag_manager_btn.clicked.connect(self.open_tag_manager_requested)
        self._tag_manager_btn.hide()
        outer.addWidget(self._tag_manager_btn)

        return widget

    def _rebuild_tag_chips(self):
        # A tag chip's remove (x) button is a QPushButton — if the user just clicked it, it
        # holds real Qt focus at this exact moment, and the loop below deletes it (and every
        # other chip). Qt does not reliably hand focus back to this panel when a focused
        # widget is destroyed — it can land on another chip's button if one survives, or drop
        # to None entirely (last/only tag removed) — either way, MainWindow._focus_allows_
        # global_shortcuts() reads "no panel-local widget has focus" once it's None, letting
        # global shortcuts (arrows -> hide_all_panels()) silently close the panel. Same class
        # of bug as _clear_tag_input/_exit_edit_mode — reclaim focus unconditionally.
        while self._tag_chip_layout.count():
            item = self._tag_chip_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.setFocus(Qt.FocusReason.OtherFocusReason)

        self._tag_chip_selected_index = -1
        self._set_tag_manager_kbd_selected(False)
        tags = self.db.get_book_tags(self._book_data['id'])
        tag_colors = {t: self.db.get_tag_color(t) for t in tags}
        for tag in tags:
            chip = _TagChip(tag)
            row = QHBoxLayout(chip)
            row.setContentsMargins(10, 5, 7, 5)
            row.setSpacing(6)
            color_hex = TAG_COLORS.get(tag_colors.get(tag)) if tag_colors.get(tag) else None
            dot = QLabel("●")
            dot.setObjectName("tag_chip_dot")
            if color_hex:
                dot.setStyleSheet(f"color: {color_hex};")
            else:
                dot.setObjectName("tag_dot_neutral")
            row.addWidget(dot)
            lbl = QLabel(tag)
            lbl.setObjectName("tag_chip_label")
            # Inert (regular cursor, no click) when this tag is already the active library
            # filter — exact string match against the snapshot taken when this panel opened
            # (see load_book), same "#tag == current search text" comparison style as the
            # author/narrator/year toggle-off. Live-scoped to library context only. Also read
            # by _tag_chip_key_event's Space/Enter branch (_tag_chip_is_clickable), so mouse
            # click and keyboard activation can never diverge on which tags are inert.
            if self._tag_chip_is_clickable(tag):
                chip.setCursor(Qt.CursorShape.PointingHandCursor)
                chip.mousePressEvent = lambda event, t=tag: self.tag_filter_requested.emit(t)
            x_btn = QPushButton("✕")
            x_btn.setObjectName("tag_chip_remove_btn")
            x_btn.setFixedSize(18, 18)
            x_btn.clicked.connect(lambda checked, t=tag: self._on_remove_tag(t))
            row.addWidget(lbl)
            row.addWidget(x_btn)
            self._tag_chip_layout.addWidget(chip)

        self._tag_input_widget.setVisible(len(tags) < 5)

        # FlowLayout.sizeHint() returns minimumSize() (a single item's size, not the
        # wrapped total) — the parent QVBoxLayout only gets the correct wrapped height
        # via heightForWidth, and that cache goes stale on shrink: removing chips down
        # to fewer wrapped lines left the input field one row lower than a fresh
        # load_book's layout pass, confirmed via a live geometry probe (container's own
        # heightForWidth recomputes correctly; the ancestor QVBoxLayout just never
        # re-queried it without an explicit invalidate+activate).
        self._tag_chip_layout.invalidate()
        self._tag_chip_container.parentWidget().layout().activate()

        self._rebuild_tag_display(tags)

    def _rebuild_tag_display(self, tags: list[str]):
        self._tag_display_tags = list(tags)
        if not tags:
            self._tag_display_label.setText("")
            self._tag_more_label.hide()
            return
        tag_colors = {t: self.db.get_tag_color(t) for t in tags} if self._book_path else {}

        # The strip is a fixed two-line QLabel, center-aligned. Rather than trust Qt's own
        # rich-text word-wrap to tell us how many tags fit (heightForWidth was found live,
        # 2026-08-13, to disagree with the actual paint in ways a pixel-grab comparison also
        # couldn't reliably catch — the label has no background of its own, so grabbing it
        # samples an undefined transparent render), each tag chip's width is measured
        # directly via QFontMetrics and packed into two lines by hand. This is fully
        # deterministic: the same numbers this method computes are the numbers that
        # actually get rendered, because THIS method decides how many chips go on each
        # line — Qt's word-wrap is only ever asked to lay out content already known to fit.
        self._lay_out_tag_slot()
        usable_w = self._tag_display_label.width() - (
            self._tag_display_label.contentsMargins().left()
            + self._tag_display_label.contentsMargins().right()
        )
        shown_count, truncated = self._pack_tag_lines(tags, usable_w)
        html = self._build_tag_display_html(tags[:shown_count], tag_colors)

        self._tag_display_label.setTextFormat(Qt.TextFormat.RichText)
        self._tag_display_label.setText(html)

        more = len(tags) - shown_count
        if truncated and more > 0:
            text_qcolor = QColor(self._theme.get("text", "#ffffff"))
            rgb = f"{text_qcolor.red()}, {text_qcolor.green()}, {text_qcolor.blue()}"
            self._tag_more_label.setText(f"+{more} more")
            self._tag_more_label.setStyleSheet(f"color: rgba({rgb}, 0.75);")
            strip_rect = QRect(self._tag_display_label.mapTo(self, QPoint(0, 0)),
                               self._tag_display_label.size())
            fm = QFontMetrics(self._tag_more_label.font())
            label_w = fm.horizontalAdvance(self._tag_more_label.text()) + 4
            label_h = fm.height() + 2
            # tag_display_label spans the full panel width, but the rest of the header's
            # content (title/author/cover) is inset 10px from the panel edge
            # (header_layout.setContentsMargins(10, ...)) — right-aligning the more-label
            # against the label's own (unindented) right edge ignored that 10px margin,
            # confirmed live (2026-08-13). Match it here so "+N more" lines up with the rest
            # of the header's right edge instead of sitting flush against the panel border.
            #
            # QRect.right()/.bottom() are Qt's documented INCLUSIVE last-pixel edge, not the
            # true edge (x()+width()/y()+height()) — using .right()/.bottom() directly here
            # was off by one, confirmed live as an 8px gap instead of the intended 10px.
            _HEADER_RIGHT_MARGIN = 10
            strip_right_edge = strip_rect.x() + strip_rect.width()
            strip_bottom_edge = strip_rect.y() + strip_rect.height()
            self._tag_more_label.setGeometry(
                strip_right_edge - label_w - _HEADER_RIGHT_MARGIN,
                strip_bottom_edge - label_h,
                label_w,
                label_h,
            )
            # Not while the file-details notice has the strip's place.
            self._tag_more_label.setVisible(not getattr(self, '_notice_on', False))
            self._tag_more_label.raise_()
        else:
            self._tag_more_label.hide()

    def _pack_tag_lines(self, tags: list[str], usable_w: int) -> tuple[int, bool]:
        """Deterministically decide how many of `tags` fit in the strip's two lines, packing
        by measured pixel width rather than trusting Qt's rich-text word-wrap to agree with
        a separate height measurement. Returns (shown_count, truncated).

        Mirrors the SAME chip shape _build_tag_display_html renders: a bullet + non-breaking
        space + tag text, sep-joined by two regular spaces between chips on the same line —
        if that HTML shape ever changes, this must change with it, or the two will disagree
        about what a "chip" costs in pixels."""
        if usable_w <= 0 or not tags:
            return len(tags), False
        fm = QFontMetrics(self._tag_display_label.font())
        sep_w = fm.horizontalAdvance("  ")
        chip_widths = [fm.horizontalAdvance(f"● {t}") for t in tags]

        # Line 1: greedily pack chips until the next one would overflow.
        line1_w = 0
        i = 0
        while i < len(tags):
            add_w = chip_widths[i] + (sep_w if i > 0 else 0)
            if line1_w + add_w > usable_w:
                break
            line1_w += add_w
            i += 1
        if i == len(tags):
            return len(tags), False  # everything fit on one line

        # Line 2: pack remaining chips, but only counting it a full fit if EVERYTHING
        # remaining fits — otherwise we need to reserve corner space for "+N more" and
        # re-pack knowing some chips must be dropped.
        remaining = tags[i:]
        remaining_widths = chip_widths[i:]
        line2_w = 0
        j = 0
        while j < len(remaining):
            add_w = remaining_widths[j] + (sep_w if j > 0 else 0)
            if line2_w + add_w > usable_w:
                break
            line2_w += add_w
            j += 1
        if j == len(remaining):
            return len(tags), False  # both lines cover everything, no truncation needed

        # Truncated: re-pack line 2 leaving room for "+N more" on its right, where N is
        # computed against whatever ends up shown (recomputed each shrink, since a smaller
        # shown_count can mean a smaller more-label, freeing a little more room — but the
        # loop is bounded and monotonic, so it always terminates).
        shown_count = i + j
        while shown_count > i:
            more_count = len(tags) - shown_count
            more_w = fm.horizontalAdvance(f"+{more_count} more") + 6 + 10  # gap + right margin
            trial_w = 0
            for k in range(shown_count - i):
                trial_w += remaining_widths[k] + (sep_w if k > 0 else 0)
            if trial_w + (sep_w if shown_count > i else 0) + more_w <= usable_w:
                break
            shown_count -= 1
        return max(shown_count, i), True

    def _build_tag_display_html(self, shown_tags: list[str], tag_colors: dict) -> str:
        sep = "  "
        dot_color  = self._theme.get("accent_light", "#ffffff")
        text_color = self._theme.get("accent_light", "#ffffff")
        parts = []
        for t in shown_tags:
            dot_html = f'<span style="color:{TAG_COLORS.get(tag_colors.get(t)) or dot_color};">&#9679;</span>'
            if self._context == 'library' and f"#{t}" != self._active_search_text:
                parts.append(
                    f'<a href="{t}" style="color:{text_color};text-decoration:none;">'
                    f'{dot_html} {t.replace(chr(32), " ")}</a>'
                )
            else:
                # Non-library context, or already the active library filter — inert.
                parts.append(f'{dot_html}<span style="color:{text_color};"> {t.replace(chr(32), " ")}</span>')
        return sep.join(parts)

    def _on_tag_display_link_activated(self, href: str) -> None:
        self.tag_filter_requested.emit(href)

    def _on_tag_more_clicked(self) -> None:
        # This book's own Tags tab (add/remove tags here) — NOT open_tag_manager_requested,
        # which opens the separate, library-wide Tag Manager panel and closes this one.
        self._select_tab_by_name("Tags")

    def refresh_tag_display(self) -> None:
        """Re-run the "+N more" fit calculation against the panel's current width. Called by
        PanelManager._start_book_detail_entry after setFixedWidth — load_book() (which runs
        before the panel is sized on a fresh-session first open) can't yet see the real
        width, so the initial call may under-truncate. Cheap and idempotent; safe to call
        any time _tag_display_tags is populated."""
        self._rebuild_tag_display(self._tag_display_tags)

    def _on_tag_completer_highlighted(self, text: str) -> None:
        """Fires when the popup's highlighted row changes (arrow-key navigation) — Qt's
        QCompleter writes that row's text into the line edit as an inline preview immediately
        BEFORE this, which is what triggers the textChanged this flag lets
        _on_tag_input_changed recognize and skip. Reset in _on_tag_input_changed itself, right
        after being read, so it only ever suppresses the ONE textChanged call it caused — a
        genuine keystroke right afterward still restarts the debounce timer normally."""
        self._tag_input_change_from_completer = True

    def _on_tag_input_changed(self, text: str):
        """Restarts the 200ms debounce that re-queries tag suggestions — UNLESS this text
        change was the completer's own arrow-key inline preview, not something the user typed.

        Root cause of a real bug, live-reported and log-confirmed 2026-09-18 ("Down-arrow
        selecting immediately... quickly selects one as if I clicked/pressed Enter on it"): no
        activation ever actually fired (confirmed via [TAGCOMPLETE-TRACE] instrumentation — no
        `activated` signal, no `_on_add_tag` call) — what the user was seeing was this method
        treating the completer's OWN inline-preview text (e.g. arrowing onto "ai [listened]"
        writes that full string into the field, standard QCompleter behavior) as if it were
        freshly typed, restarting the debounce timer, and 200ms later re-querying suggestions
        for that one exact string — which of course narrows the list to 1 result and reshapes
        the popup, visually reading as "the arrow key just picked something." Confirmed directly
        in the log: a Down press at 05:05:47,655 was followed ~193ms later by
        `_do_tag_suggestions firing... text='ai [listened]' suggestions=1` — the debounced
        re-query firing against the PREVIEW text, not anything the user had typed."""
        if self._tag_input_change_from_completer:
            self._tag_input_change_from_completer = False
            return
        self._tag_suggest_timer.start()  # restarts if already running

    def _do_tag_suggestions(self):
        """Re-queries the DB 200ms after the last keystroke (_tag_suggest_timer) and refreshes
        the completer's model. Qt's QLineEdit/QCompleter wiring re-filters the model IMMEDIATELY
        on every keystroke (Qt.MatchStartsWith against whatever the model currently holds), well
        before this debounced re-query fires — so for one keystroke's worth of time, the popup is
        showing matches against the PREVIOUS prefix's result set, not the new prefix. Reported
        live 2026-09-18: typing "ai: s" right after "ai:" showed zero matches, because "ai:
        scott brick" wasn't among the OLD prefix's cached rows the instant-filter pass had to
        work with — even though the tag genuinely matches and the debounced re-query below would
        have found it. Explicitly calling complete() after the model update — rather than relying
        on Qt to notice the model changed on its own — is also what's needed to re-run the popup's
        geometry calculation against the new row count; without it, once the popup has already
        opened at some row count, a later update to a LARGER row count leaves the popup's height
        unchanged (a scrollbar appears instead of the popup growing), also reported live the same
        session ("the dropdown menu doesn't expand beyond the previous one or two hits")."""
        text = self._tag_input.text().strip()
        if text and self._book_path:
            suggestions = self.db.get_tag_suggestions(text, self._book_data['id'])
            self._tag_completer_model.setStringList(suggestions)
            self._style_completer_popup()
            if self._tag_input.hasFocus() and suggestions:
                self._tag_completer.complete()
        else:
            self._tag_completer_model.setStringList([])

    def _on_tag_completer_activated(self, text: str):
        self._tag_input.setText(text)
        self._on_add_tag()

    def _on_tag_return_pressed(self) -> None:
        """`QLineEdit.returnPressed` and `QCompleter.activated` BOTH fire for the
        same Enter keypress when a popup row is highlighted (confirmed directly:
        `returnPressed` fires first, `activated` second, each independently
        calling `_on_add_tag`) — live-reported and screenshot-confirmed
        2026-09-22: arrowing onto "ai: roy dotrice" from a typed "ai: r" and
        pressing Enter added BOTH tags as separate chips, and left the field
        non-empty (whichever handler ran second saw the other's leftover text).
        `activated` already fully owns the popup-selection case (it does its own
        `setText` + `_on_add_tag`), so when a valid row is highlighted this
        declines entirely and lets `activated` be the sole caller. Checking the
        popup's OWN highlighted index (`currentIndex`), not `popup().isVisible()`,
        is what makes this reliable — the popup has typically already closed by
        the time `returnPressed` runs, so visibility can't distinguish the two
        cases, but the highlighted index still reflects the selection that was
        live at the moment Enter was pressed."""
        popup = self._tag_completer.popup()
        if popup is not None and popup.currentIndex().isValid():
            return
        self._on_add_tag()

    def _select_tab_by_name(self, tab: str) -> None:
        for i in range(self.tabs.count()):
            if self.tabs.tabText(i).lower() == tab.lower():
                self.tabs.setCurrentIndex(i)
                break

    def _on_tags_tab(self) -> bool:
        """True iff the Tags tab is the currently-shown tab. Keyed on tab text (not a hardcoded
        index) so it survives any future tab reorder."""
        return self.tabs.tabText(self.tabs.currentIndex()) == "Tags"

    def _on_info_tab(self) -> bool:
        """True iff the currently-shown tab is a read-only info tab (Stats or History) — the
        two tabs with no interactive body content of their own, so Tab binds to the shared
        metadata header (enter edit) there. Keyed on tab text, not an index."""
        return self.tabs.tabText(self.tabs.currentIndex()) in ("Stats", "History")

    def _on_history_tab(self) -> bool:
        """True iff the History tab is the currently-shown tab. Keyed on tab text, matching
        _on_tags_tab/_on_info_tab's convention — used by keyPressEvent's Up/Down/Del row nav,
        which is History-specific unlike _on_info_tab (Stats has no row list)."""
        return self.tabs.tabText(self.tabs.currentIndex()) == "History"

    def _on_cover_tab(self) -> bool:
        """True iff the Cover tab is the currently-shown tab. Keyed on tab text, matching
        _on_tags_tab's convention. Used by keyPressEvent to route Up/Down/Space/Enter/Del/
        F-T-S-C to the cover panel instead of their top-level meanings while this tab is
        active — see the keyPressEvent docstring for why Cover-tab F must win over the
        top-level finished-toggle F."""
        return self.tabs.tabText(self.tabs.currentIndex()) == "Cover"

    def _clear_tag_input(self) -> None:
        """Clear the tag-add field and drop its focus — the shared 'leave the field' action for
        both Escape and Tab-away (they're the same gesture: abandon the half-typed tag). No
        prior value to revert to, so 'revert' is just clear.

        clearFocus() alone leaves QApplication.focusWidget() at None, not this panel — Qt does
        NOT automatically reassign a cleared child's focus back to its parent. With nothing
        panel-local holding focus, MainWindow._focus_allows_global_shortcuts() then reads True
        and the global dispatcher takes over: any arrow/Space/etc. press fires the GLOBAL
        transport action instead of this panel's own keyPressEvent — and since handle_rewind/
        handle_forward/hide_all_panels-reaching handlers call hide_all_panels() unconditionally,
        this silently closed the whole panel (confirmed live, 2026-07-12). Fix: explicitly
        reclaim focus for the panel itself afterward, same target _claim_panel_focus already
        grants StrongFocus to on open.

        The completer's popup must be closed explicitly too (2026-09-18 fix) — confirmed directly
        (an isolated QLineEdit+QCompleter test) that `clearFocus()` does NOT close an open
        QCompleter popup; it stays visible, orphaned, floating over the now-cleared/defocused
        field. Reported live as Tab wiping the typed text but leaving "the caret still flashing"
        with typing then broken or limited to one character — the visible artifact was this
        leftover popup, not the QLineEdit's own caret. `hidePopup()` is what a completer's own
        Escape/QLineEdit-focus-loss code path calls internally; calling it explicitly here closes
        the same gap this app-level Tab/Escape gesture doesn't otherwise trigger."""
        self._tag_completer.popup().hide()
        self._tag_input.clear()
        self._tag_input.clearFocus()
        self.setFocus(Qt.FocusReason.OtherFocusReason)

    def _cycle_metadata_field(self, backward: bool) -> None:
        """Move focus to the next/previous inline-metadata header field (title → author →
        narrator → year, wrapping), while in edit mode. Called from the Tab/Backtab handler
        (eventFilter, which consumes the event so it never leaks to the library) AND from
        keyPressEvent's Up/Down-while-editing branch (added 2026-07-12 — Up/Down have no
        native QLineEdit meaning, so without this they fell through to whatever tab-local
        binding was active, e.g. History row selection, while the user was mid-edit). All four
        fields are visible+editable during edit mode (_enter_edit_mode), so no visibility
        filtering is needed."""
        fields = [self._title_label, self._author_label,
                  self._narrator_label, self._year_label]
        try:
            i = fields.index(QApplication.focusWidget())
        except ValueError:
            i = 0  # focus somewhere else in the panel — enter at the first field
            fields[0].setFocus(Qt.FocusReason.TabFocusReason)
            return
        nxt = fields[(i + (-1 if backward else 1)) % len(fields)]
        nxt.setFocus(Qt.FocusReason.TabFocusReason)

    def _on_add_tag(self):
        tag = self._tag_input.text().strip().lower()
        if not tag or not self._book_path:
            return
        reason = self.db.add_book_tag(self._book_path, tag, book_id=self._book_data['id'])
        if reason == "ok":
            self._tag_completer_model.setStringList([])
            self._tag_input.clear()
            self._rebuild_tag_chips()
            self._set_tag_cap_message(False)
            self.tags_changed.emit()
        else:
            self._tag_input.setStyleSheet("border: 1px solid red;")
            from PySide6.QtCore import QTimer
            QTimer.singleShot(800, lambda: self._tag_input.setStyleSheet(""))
            if reason == "global_limit":
                self._set_tag_cap_message(True)

    def _set_tag_cap_message(self, showing: bool) -> None:
        """Shows/hides the persistent "50 tag limit reached" message — separate from the
        field's own momentary red-border flash, which fires on every rejection reason and
        clears itself after 800ms regardless. This message is sticky: once shown, it stays
        up until load_book (next panel open) or close explicitly clear it — never auto-hides
        on its own timer, and never while the panel is mid-slide (the caller only ever flips
        this outside that window: load_book runs before the slide starts, and the real cap
        state can only change — via _on_remove_tag's own re-check below — while the panel is
        already fully open and idle). _tag_cap_message_showing is the flag _on_remove_tag
        reads to decide whether its extra re-check below needs to run at all."""
        if showing == self._tag_cap_message_showing:
            return
        self._tag_cap_message_showing = showing
        self._tag_cap_message.setVisible(showing)

    def _on_remove_tag(self, tag: str):
        if self._book_path:
            self.db.remove_book_tag(self._book_data['id'], tag)
            self._rebuild_tag_chips()
            # Only worth checking while the cap message is actually showing — removing a tag
            # can free up a global slot (if this book held the LAST copy of some OTHER tag),
            # but that's only relevant to re-check if the user is currently blocked by it.
            # Cheap query either way (COUNT(DISTINCT tag)), but there's no reason to run it on
            # every ordinary tag removal.
            if self._tag_cap_message_showing and self.db.get_unique_tag_count() < 50:
                self._set_tag_cap_message(False)
            self.tags_changed.emit()

    def _tag_chip_is_clickable(self, tag: str) -> bool:
        """Whether a chip for `tag` should act as a library-filter trigger — shared by the
        mouse's own mousePressEvent monkeypatch (_rebuild_tag_chips) and the keyboard's
        Space/Enter (_tag_chip_key_event), so the two can never disagree on which tags are
        inert. Same "#tag == current search text" comparison as the author/narrator/year
        toggle-off, live-scoped to library context only — outside the library context there
        is no active search text to compare against, so a chip has nothing keyboard
        Space/Enter could meaningfully do (see _tag_chip_key_event's own Space/Enter branch)."""
        return self._context == 'library' and f"#{tag}" != self._active_search_text

    def _tag_chip_rows(self) -> list:
        """The tag chip grid's widgets grouped into real visual rows, for Up/Down's
        column-aware move — same purpose as ThemeManager.swatch_grid_rows() for the Themes
        swatch grid, but derived directly from live geometry (chip.y()) rather than a
        bin-packing cache, since FlowLayout has already laid the chips out by the time this
        runs and there is no separate packing step to cache. Chips are grouped by identical
        y() (FlowLayout lays out a full row at one y before advancing) — relies on
        FlowLayout.setGeometry having already run for this frame, true any time a key
        handler reads this (the grid is visible and laid out before it can hold focus)."""
        rows = []
        for chip in self._tag_chips():
            y = chip.y()
            if rows and rows[-1][0].y() == y:
                rows[-1].append(chip)
            else:
                rows.append([chip])
        return rows

    def _select_tag_chip(self, new_index: int) -> None:
        """Move the keyboard cursor to `new_index` in the flat chip list, updating both
        _tag_chip_selected_index and the two chips' own visual state. Shared tail for every
        arrow branch in _tag_chip_key_event."""
        chips = self._tag_chips()
        if 0 <= self._tag_chip_selected_index < len(chips):
            chips[self._tag_chip_selected_index].set_keyboard_selected(False)
        self._tag_chip_selected_index = new_index
        chips[new_index].set_keyboard_selected(True)

    def _set_tag_manager_kbd_selected(self, selected: bool) -> None:
        """Sets/clears the "Tag management" virtual keyboard-cursor state — see
        _tag_manager_kbd_selected's own comment in __init__ for why this is a plain flag +
        QSS property rather than real Qt focus. No-op if already correct, same guard shape
        as _TagChip.set_keyboard_selected."""
        if selected == self._tag_manager_kbd_selected:
            return
        self._tag_manager_kbd_selected = selected
        self._tag_manager_btn.setProperty("keyboard_selected", "true" if selected else "false")
        self._tag_manager_btn.style().unpolish(self._tag_manager_btn)
        self._tag_manager_btn.style().polish(self._tag_manager_btn)

    def _tag_chip_key_event(self, key) -> bool:
        """Tags-tab-local key handling for the tag chip grid AND the "Tag management"
        button one step past it. Returns True if the key was claimed here (caller must not
        also apply a top-level meaning to the same press) — same contract as
        _history_key_event/_cover_key_event.

        Design settled 2026-09-19 (TODO.md), confirmed directly by Pryme via AskUserQuestion
        before implementation:
          * Down (from no chip selected, i.e. wherever else focus was on the tab) enters the
            grid at the FIRST chip. This is the sole entry point — there is no Up-from-
            elsewhere-on-the-tab entry, mirroring the Themes swatch grid's own Down-only
            entry via _focus_settings_control.
          * Left/Right, once a chip is selected: reading-order wrap ACROSS rows — past the
            last chip of a row, Right continues onto the next row's first chip; past a row's
            first chip, Left continues onto the previous row's last chip. Off the very first
            chip, Left is a no-op (nowhere to go — Tab is the only way to reach the text
            field, deliberately excluded from arrow reach, see below). Off the very LAST
            chip, Right moves to "Tag management" — the ONE boundary that continues past the
            grid rather than stopping/wrapping within it, deliberately asymmetric with the
            text-field exclusion.
          * Up/Down, once a chip is selected: column-aware move to the row above/below,
            clamped to that row's own (possibly shorter) length — same shape as the Themes
            swatch grid's Up/Down. Down off the LAST row also reaches "Tag management".
          * Once on "Tag management": Up/Left return to the LAST chip (the mirror-image
            boundary); Space/Enter activates it (open_tag_manager_requested, the same
            signal its own click() already emits).
          * The tag-add TEXT FIELD is explicitly OUT of arrow-key reach at every boundary —
            it stays reachable by Tab only (the existing two-state toggle in eventFilter is
            unchanged). This was chosen specifically to keep arrow-navigation and
            Tab-navigation as two clean, non-overlapping mechanisms.
          * Del removes the selected chip's tag from the book (_on_remove_tag) — same action
            the mouse's own × button performs. Not applicable to "Tag management".
          * Space/Enter on a chip activates it exactly like a mouse click would
            (_tag_chip_is_clickable's own inert-tag exclusion applies identically) — sets it
            as the active library filter when Book Detail was opened from the Library; a
            no-op (but still consumed, matching every other tab's "claimed, nothing to do"
            shape) otherwise, since there is no non-library click behavior for a tag chip to
            mirror.
          * 1-5 jump straight to the Nth chip (the per-book tag limit is 5, so this covers
            every possible position) — a no-op if that position doesn't exist. These fire
            regardless of whether a chip is already selected, same as the Themes/Library
            digit-jump conventions elsewhere in the app. Also exits "Tag management" back to
            a chip, same as Left/Up would.
          * "G" to open the Tags panel directly was considered and explicitly dropped by
            Pryme ("I am not keen on this") — not bound here or anywhere in this method.
        """
        chips = self._tag_chips()
        n = len(chips)

        if self._tag_manager_kbd_selected:
            if key in (Qt.Key.Key_Up, Qt.Key.Key_Left):
                self._set_tag_manager_kbd_selected(False)
                if n:
                    self._select_tag_chip(n - 1)
                return True
            if key in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self.open_tag_manager_requested.emit()
                return True
            digit_keys = {Qt.Key.Key_1: 0, Qt.Key.Key_2: 1, Qt.Key.Key_3: 2,
                          Qt.Key.Key_4: 3, Qt.Key.Key_5: 4}
            if key in digit_keys and digit_keys[key] < n:
                self._set_tag_manager_kbd_selected(False)
                self._select_tag_chip(digit_keys[key])
                return True
            return False

        digit_keys = {
            Qt.Key.Key_1: 0, Qt.Key.Key_2: 1, Qt.Key.Key_3: 2,
            Qt.Key.Key_4: 3, Qt.Key.Key_5: 4,
        }
        if key in digit_keys:
            idx = digit_keys[key]
            if idx < n:
                self._select_tag_chip(idx)
            return True

        if n == 0:
            # No tags on this book — nothing to navigate onto; only "Tag management" is a
            # possible target, but it lives outside this grid and is reached via Tab/the
            # generic settings-arrow dispatch, same as when the grid has never been entered.
            return False

        if self._tag_chip_selected_index == -1:
            if key == Qt.Key.Key_Down:
                self._select_tag_chip(0)
                return True
            return False  # not yet in the grid — every other key falls through

        idx = self._tag_chip_selected_index

        if key == Qt.Key.Key_Delete or key == Qt.Key.Key_X:
            self._on_remove_tag(chips[idx].tag)
            return True

        if key in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            tag = chips[idx].tag
            if self._tag_chip_is_clickable(tag):
                self.tag_filter_requested.emit(tag)
            return True

        if key == Qt.Key.Key_Right:
            if idx + 1 < n:
                self._select_tag_chip(idx + 1)
            else:
                self._enter_tag_manager_from_grid()
            return True

        if key == Qt.Key.Key_Left:
            if idx > 0:
                self._select_tag_chip(idx - 1)
            # else: no-op — the text field is deliberately not arrow-reachable (Tab only).
            return True

        if key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            rows = self._tag_chip_rows()
            # Find the selected chip's (row, col) — derived fresh each time rather than
            # tracked separately, since _tag_chip_selected_index is the single source of
            # truth for "which chip" and row/col are just a view onto that.
            row_i = col_i = 0
            for r_i, row in enumerate(rows):
                if chips[idx] in row:
                    row_i, col_i = r_i, row.index(chips[idx])
                    break
            if key == Qt.Key.Key_Down:
                if row_i + 1 < len(rows):
                    target_row = rows[row_i + 1]
                    self._select_tag_chip(chips.index(target_row[min(col_i, len(target_row) - 1)]))
                else:
                    self._enter_tag_manager_from_grid()
            else:  # Key_Up
                if row_i > 0:
                    target_row = rows[row_i - 1]
                    self._select_tag_chip(chips.index(target_row[min(col_i, len(target_row) - 1)]))
                # else: no-op — row 0, nothing above (Down is the sole entry point; Up here
                # would have nowhere meaningful to exit to, unlike the swatch grid's tab bar).
            return True

        return False

    def _enter_tag_manager_from_grid(self) -> None:
        """Right/Down off the grid's last chip lands on "Tag management" — the one boundary
        that continues past the grid rather than stopping/wrapping within it (see
        _tag_chip_key_event's own docstring). No-op if the button isn't currently visible
        (hidden entirely when this panel was opened FROM the Tags panel — see its
        setVisible(context != 'tags') call site — in which case there is genuinely nowhere
        for Right/Down to go past the last chip, so the key is still consumed but does
        nothing, matching every other "claimed, nothing to do" shape in this dispatch)."""
        if not self._tag_manager_btn.isVisible():
            return
        self._clear_tag_chip_selection()
        self._set_tag_manager_kbd_selected(True)

    def _sync_header_from_fields(self):
        self._title_label.setText(self._book_data.get('title') or self._book_data.get('book_title', ''))
        self._author_label.setText(self._book_data.get('author') or self._book_data.get('book_author', ''))
        narrator = self._book_data.get('narrator', '')
        self._narrator_label.setText(narrator)
        year = self._book_data.get('year')
        self._year_label.setText(str(year) if year else '')
        if not self._editing:
            for field in (self._title_label, self._author_label,
                          self._narrator_label, self._year_label):
                field.setCursorPosition(0)

    def on_book_reread(self, path: str) -> None:
        """A scan re-read this book's files (Plan_261223 section 5): show its new title,
        author, narrator, year, header cover and duration. While a field is being edited the
        four fields are left alone, so a re-read never replaces what Pryme is typing; it is
        remembered, and applied on Esc or taken into the save (round I item 1). The cover
        and duration don't touch the fields, so they show at once either way."""
        if not self._book_path or self._book_path != path:
            return
        book = self.db.get_book(path)
        if book is None:
            return
        self._apply_reread_extras(book)
        if self._editing:
            self._reread_during_edit = True
            return
        self._book_data.update({'title': book.title or '', 'author': book.author or '',
                                'narrator': book.narrator or '', 'year': book.year})
        self._sync_header_from_fields()
        self._refresh_file_notice(trigger="re-read")

    def _apply_reread_extras(self, book) -> None:
        """A re-read's cover and duration: the header cover, the duration label and the
        Stats tab's Remaining and furthest-position bar."""
        old_duration = self._book_data.get('duration')
        self._book_data.update({'cover_path': book.cover_path, 'duration': book.duration})
        self._reload_header_cover()
        if book.duration != old_duration:
            self._update_duration_label()
            self._refresh_stats(rebuild_history=False)

    # --- The file-details notice (review/Plan_261224_locked_field_notice.md) ----------------

    _NOTICE_FADE_MS = 200
    _FILE_FIELDS = ('title', 'author', 'narrator', 'year')

    def _file_field(self, field):
        return {'title': self._title_label, 'author': self._author_label,
                'narrator': self._narrator_label, 'year': self._year_label}[field]

    def _differing_file_values(self) -> dict:
        """The file's values that differ from what the header holds (Pryme's)."""
        return {f: v for f, v in self._file_values.items()
                if v != self._file_field(f).text()}

    def set_file_details(self, values, animate=False, trigger="set") -> None:
        """The book's file values for the notice ({field: value}, None or {} for none). With
        ``animate``, the notice and the tags cross-fade; otherwise it is simply there or not.
        Newer values replace older ones, also while the file's version is showing."""
        values = values if isinstance(values, dict) else {}
        before = sorted(getattr(self, '_file_values', None) or {})
        self._file_values = {f: str(v) for f, v in values.items()
                             if f in self._FILE_FIELDS and v not in (None, '')}
        self._sync_file_notice(animate)
        after = sorted(self._file_values)
        if after != before:
            self._log_meta(f"notice {before} -> {after} ({trigger})")

    def notify_file_details(self, path: str) -> None:
        """New file values for ``path`` (a re-read): asked of file_details_provider, and shown
        with a fade if this panel is open on that book."""
        if not self._book_path or path != self._book_path:
            return
        self._refresh_file_notice(trigger="new file values")

    def _refresh_file_notice(self, trigger="refresh") -> None:
        """The notice as the provider has it now, faded in or out if the panel is open."""
        provider = getattr(self, 'file_details_provider', None)
        if provider is None or not self._book_path:
            return
        self.set_file_details(provider(self._book_path), animate=self.isVisible(),
                              trigger=trigger)

    def _sync_file_notice(self, animate) -> None:
        if not self._differing_file_values():
            self._file_values = {}
            self._file_shown = False
            self._comparing = False
        self._show_file_notice(bool(self._file_values), animate)
        self._apply_file_view()
        self._paint_meta_icon()

    _COMPARE_CONTEXT = 8        # at least this many characters before the first difference

    def _compare_start(self, field, mine: str, theirs: str) -> int:
        """Where both versions start while comparing: 0 if their first difference already
        shows, else a word or two before it (at least _COMPARE_CONTEXT characters), as far
        back as still lets the difference show."""
        d = 0
        for a, b in zip(mine, theirs):
            if a != b:
                break
            d += 1
        fm = QFontMetrics(field.font())
        avail = field.width() - 5            # the at-rest inset, see _ElidingLineEdit
        ell = fm.horizontalAdvance("…")

        def shows(text):
            return (fm.horizontalAdvance(text) <= avail
                    or fm.horizontalAdvance(text[:d + 1]) + ell <= avail)
        if shows(mine) and shows(theirs):
            return 0

        def fits_from(start):
            return ell + fm.horizontalAdvance(mine[start:d + 1]) + ell <= avail
        start = d
        while start > 0:
            # Back to the start of the previous word.
            prev = mine.rfind(" ", 0, max(0, start - 1))
            candidate = prev + 1 if prev >= 0 else 0
            if not fits_from(candidate):
                break
            start = candidate
            if d - start >= self._COMPARE_CONTEXT:
                break
        if start == d:                         # a single long word: characters, not words
            start = max(0, d - self._COMPARE_CONTEXT)
            while start < d and not fits_from(start):
                start += 1
        return start

    def _apply_file_view(self) -> None:
        diff = self._differing_file_values()
        # Changed fields keep their normal text colour in both versions; a bar beside each
        # marks them for as long as the notice is there.
        self._header.set_bars([self._file_field(f) for f in self._FILE_FIELDS if f in diff],
                              QColor(file_notice_colors(self._theme)['bar']))
        for f in self._FILE_FIELDS:
            w = self._file_field(f)
            start = (self._compare_start(w, w.text(), diff[f])
                     if f in diff and self._comparing else 0)
            if f in diff and self._file_shown:
                w.set_shown(diff[f], None, start)
                w.setToolTip(diff[f] if start else "")
            else:
                w.set_shown(None, None, start)
                w.setToolTip(w.text() if start else "")
        self._file_notice.set_showing_file(self._file_shown)

    def _lay_out_tag_slot(self) -> None:
        """Both widgets of the tag slot at the slot's rect now. The slot's own geometry is
        set by the panel's layout at once, even while hidden; the stacked layout only runs
        at the slot's Resize event, which Qt holds back while the panel is hidden."""
        self._tag_slot_layout.setGeometry(self._tag_slot.rect())
        # The notice's own layout likewise, so its links are in place on its first frame.
        self._file_notice.layout().setGeometry(self._file_notice.rect())

    def _show_file_notice(self, on: bool, animate: bool) -> None:
        self._lay_out_tag_slot()
        if self._notice_fade is not None:
            self._notice_fade.stop()
            self._end_notice_fade()
        if on == self._notice_on:
            return
        self._notice_on = on
        if not animate:
            self._file_notice.setVisible(on)
            self._tag_display_label.setVisible(not on)
            self._rebuild_tag_display(self._tag_display_tags)
            if on:
                self._file_notice.raise_()
            return
        # Cross-fade in one place: both shown, opacities moving in opposite directions.
        self._file_notice.show()
        self._file_notice.raise_()
        self._tag_display_label.show()
        if not on:
            self._rebuild_tag_display(self._tag_display_tags)
        group = QParallelAnimationGroup(self)
        fading = [(self._file_notice, on)]
        fading.append((self._tag_display_label, not on))
        if self._tag_more_label.isVisible() or not on:
            fading.append((self._tag_more_label, not on))
        for widget, fade_in in fading:
            effect = QGraphicsOpacityEffect(widget)
            effect.setOpacity(0.0 if fade_in else 1.0)
            widget.setGraphicsEffect(effect)
            anim = QPropertyAnimation(effect, b"opacity", group)
            anim.setDuration(self._NOTICE_FADE_MS)
            anim.setStartValue(effect.opacity())
            anim.setEndValue(1.0 if fade_in else 0.0)
            group.addAnimation(anim)
        self._notice_fade_widgets = [w for w, _ in fading]
        group.finished.connect(self._end_notice_fade)
        self._notice_fade = group
        group.start()

    def _end_notice_fade(self) -> None:
        """The fade's end (or its interruption): final visibility, and no effects left."""
        if self._notice_fade is None:
            return
        self._notice_fade = None
        for w in getattr(self, '_notice_fade_widgets', []):
            w.setGraphicsEffect(None)
        self._notice_fade_widgets = []
        on = self._notice_on
        self._file_notice.setVisible(on)
        self._tag_display_label.setVisible(not on)
        if on:
            self._tag_more_label.hide()
        else:
            self._rebuild_tag_display(self._tag_display_tags)

    def _reset_file_view(self) -> None:
        """Back to Pryme's version, from the start (on close, and before an edit)."""
        self._file_shown = False
        self._comparing = False
        self._apply_file_view()

    def _on_file_notice_toggle(self) -> None:
        if self._editing:
            self._exit_edit_mode(save=False)
        self._file_shown = not self._file_shown
        self._comparing = True
        self._apply_file_view()

    def _on_file_notice_use(self) -> None:
        """Every differing field takes the file's value and is saved; the notice is
        cleared and the book stays locked (round G: a later tag change raises a notice
        again)."""
        if self._editing:
            self._exit_edit_mode(save=False)
        diff = self._differing_file_values()
        path = self._book_path
        for f, v in diff.items():
            self._book_data[f] = parse_year(v) if f == 'year' else v
        d = self._book_data
        year = d.get('year')
        title, author = d.get('title') or '', d.get('author') or ''
        narrator = d.get('narrator') or ''
        if self.db.update_book_metadata(path, title, author, narrator,
                                        str(year) if year is not None else ''):
            self.db.clear_tag_notice(path)
            self._log_meta(f"Use file's: {', '.join(diff) or 'nothing'}")
            self.metadata_saved.emit(d.get('id'), title, author, narrator, parse_year(year))
        self._file_values = {}
        self._sync_header_from_fields()
        self._sync_file_notice(animate=True)
        if self._meta_state == _MetaActionState.LOCKED and not any(self._locks.values()):
            self._set_meta_state(_MetaActionState.HIDDEN)

    def _on_file_notice_keep(self) -> None:
        """Pryme's values stay; no notice until a tag changes again."""
        if self._editing:
            self._exit_edit_mode(save=False)
        self.db.clear_tag_notice(self._book_path)
        self._log_meta("Keep mine")
        self._file_values = {}
        self._sync_file_notice(animate=True)

    def _reload_header_cover(self) -> None:
        """The header cover resolved as load_book does: the book's active cover (a custom
        one, or the scanner's thumbnail), read from disk so a rewritten thumbnail shows. If it
        can't be loaded, the cover showing stays (no placeholder over a real cover)."""
        cover_path = self.db.get_active_cover_path(self._book_path) if self._book_path else None
        if not cover_path or not os.path.exists(cover_path):
            return
        fresh = QPixmap()
        fresh.load(cover_path)
        if not fresh.isNull():
            self._apply_cover(fresh)

    def on_book_relinked(self, old_path: str, new_path: str) -> None:
        """The scanner moved a book's row to a new folder. If this panel holds that book,
        follow the new path: its cover and metadata writes go through _book_path."""
        if self._book_path and self._book_path == old_path:
            self._book_path = new_path
            if isinstance(self._book_data, dict):
                for key in ('path', 'book_path'):
                    if key in self._book_data:
                        self._book_data[key] = new_path
            # The cover tab keeps its own copy for add/delete/set-active.
            if getattr(self._cover_panel, '_book_path', None) == old_path:
                self._cover_panel._book_path = new_path

    def load_book(self, book_data: dict, tab: str = 'stats', context: str = '',
                  active_search_text: str = ''):
        # Start the tag-add field empty on every fresh open. Nothing else clears it (it's only
        # cleared on a successful add), so a half-typed tag left behind by a previous session —
        # e.g. closed via the button, or the panel dismissed some other way — would otherwise
        # reappear here. Escape while the field is focused also clears it (see eventFilter).
        self._tag_input.clear()
        self._set_tag_cap_message(False)
        self._context = context
        # Snapshot of the library's search field text at the moment this panel opened (library
        # context only matters here — see _rebuild_tag_chips/_rebuild_tag_display). Used to make
        # a tag chip inert when it's already the active filter, so re-clicking it can't happen.
        self._active_search_text = active_search_text
        self._tag_manager_btn.setVisible(context != 'tags')
        # Off until the caller offers it (PanelManager.open_book_detail, after this load).
        self._play_offered = False
        self._play_overlay.set_offered(False)
        self._book_path = book_data.get('path') or book_data.get('book_path')
        # Per-book settings (speed, EQ) are keyed by books.id (2026-11-18). Library rows carry
        # 'id', Stats rows 'book_id'; anything else is looked up by path.
        self._book_id = (book_data.get('id') or book_data.get('book_id')
                         or self.db.get_book_id(self._book_path))
        self._book_data = book_data
        if 'duration' not in book_data:
            full = self.db.get_book(self._book_path)
            if full:
                self._book_data = {
                    'path': full.path,
                    'id': full.id,
                    'title': full.title,
                    'author': full.author,
                    'narrator': full.narrator or '',
                    'year': full.year,
                    'cover_path': full.cover_path,
                    'duration': full.duration,
                }

        _book_dict = self.db.get_book_dict(self._book_path)
        # Keep progress in _book_data current — it's the discrete saved position
        # used by _refresh_stats to compute "Remaining" (not furthest_position).
        if _book_dict:
            self._book_data['progress'] = _book_dict.get('progress', 0.0)
        self._is_archived = (
            _book_dict is None or
            bool(_book_dict.get('is_deleted')) or
            bool(_book_dict.get('is_excluded')) or
            bool(_book_dict.get('is_missing'))
        )
        # Two independent reasons get two independent icons, never both for
        # the SAME reason: ghost = user-excluded specifically; gravestone =
        # gone from disk, which covers BOTH is_missing (scanner-detected,
        # file vanished while still tracked) and is_deleted (location
        # removed) — a book can show both icons together (e.g. excluded AND
        # missing), but is_missing alone no longer also lights the ghost.
        self._is_excluded = bool(_book_dict and _book_dict.get('is_excluded'))
        self._is_missing = bool(_book_dict and (
            _book_dict.get('is_missing') or _book_dict.get('is_deleted')
        ))

        pixmap = QPixmap()
        cover_path = self.db.get_active_cover_path(self._book_path)
        if cover_path and os.path.exists(cover_path):
            pixmap.load(cover_path)
        if pixmap.isNull():
            color = self._theme.get('placeholder_stats',
                self._theme.get('placeholder_cover',
                    self._theme.get('library_narrator',
                        self._theme.get('text', '#888888'))))
            icon = _render_logo_placeholder(color, 80)
            pixmap = QPixmap(80, 120)
            pixmap.fill(Qt.transparent)
            p = QPainter(pixmap)
            p.drawPixmap(0, (140 - 100) // 2, icon)
            p.setPen(QColor(color))
            p.drawRect(pixmap.rect().adjusted(1, 1, -1, -1))
            p.end()
        if not pixmap.isNull():
            self._apply_cover(pixmap)

        self._editing = False
        self._exit_edit_mode(save=False)
        self._sync_header_from_fields()

        self._duration_show_adjusted = False
        self._update_duration_label()

        self._rebuild_tag_chips()

        # The file-details notice: a waiting one is simply there when the panel opens.
        self._file_shown = False
        self._comparing = False
        self.set_file_details(
            self.file_details_provider(self._book_path)
            if self.file_details_provider is not None and self._book_path else None,
            animate=False, trigger="opened")

        self._select_tab_by_name(tab)

        self._cover_panel.load_book(self._book_path)
        self._eq_tab.load_book(self._book_id)
        self._refresh_stats()
        self._remove_btn.setVisible(not self._is_excluded and not self._is_archived)
        self._ghost_label.setVisible(self._is_excluded)
        if self._is_excluded:
            pixmap = load_themed_icon("ghost.svg", self._theme.get("accent", "#888888"), 16, 0.7)
            self._ghost_label.setPixmap(pixmap)
        self._missing_label.setVisible(self._is_missing)
        if self._is_missing:
            pixmap = load_themed_icon("missing.svg", self._theme.get("accent", "#888888"), 16, 0.7)
            self._missing_label.setPixmap(pixmap)
        self._locks = self.db.get_metadata_locks(self._book_path)
        if any(self._locks.values()):
            self._set_meta_state(_MetaActionState.LOCKED)
        else:
            self._set_meta_state(_MetaActionState.HIDDEN)

    def set_play_offered(self, offered: bool) -> None:
        """Whether the cover offers a play button. The caller decides context and whether
        the book is already loaded; an archived book never offers it."""
        self._play_offered = offered
        self._sync_play_overlay()

    def _sync_play_overlay(self) -> None:
        self._play_overlay.set_offered(self._play_offered and not self._is_archived)

    def _on_play_clicked(self) -> None:
        if self._book_path and self._play_offered and not self._is_archived:
            # One-shot: the panel is closing, so a second click or P during the slide-out
            # must not request the same switch again.
            self.set_play_offered(False)
            self.play_requested.emit(self._book_path)

    def _on_cover_panel_changed(self, cover_path: str):
        self.active_cover_changed.emit(self._book_path or "", cover_path)

    def _apply_cover(self, pixmap: QPixmap) -> None:
        if self._is_archived:
            pixmap = to_grayscale(pixmap)
        scaled = pixmap.scaled(
            80, 120,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self._cover_label.setPixmap(scaled)
        self._cover_label.setFixedHeight(scaled.height())
        self._play_overlay.setGeometry(0, 0, self._cover_label.width(), scaled.height())

    def _refresh_header_cover(self, file_path: str):
        pixmap = QPixmap()
        if file_path and os.path.exists(file_path):
            pixmap.load(file_path)
        if pixmap.isNull():
            color = self._theme.get('placeholder_stats',
                self._theme.get('placeholder_cover',
                    self._theme.get('library_narrator',
                        self._theme.get('text', '#888888'))))
            icon = _render_logo_placeholder(color, 80)
            pixmap = QPixmap(80, 120)
            pixmap.fill(Qt.transparent)
            p = QPainter(pixmap)
            p.drawPixmap(0, (120 - 80) // 2, icon)
            p.setPen(QColor(color))
            p.drawRect(pixmap.rect().adjusted(1, 1, -1, -1))
            p.end()
        if not pixmap.isNull():
            # TODO: verify _refresh_header_cover scaling matches load_book (setFixedHeight was absent here)
            self._apply_cover(pixmap)

    def _update_duration_label(self):
        duration = self._book_data.get('duration') or 0.0
        if not duration:
            self._duration_label.setVisible(False)
            self._duration_label.setCursor(Qt.ArrowCursor)
            return

        speed = self.config.get_book_speed(self._book_id)
        if speed is None:
            speed = self.config.get_default_speed()
        is_1x = speed is None or abs(speed - 1.0) < 1e-9
        effective_speed = 1.0 if is_1x else speed

        if self._duration_show_adjusted and not is_1x:
            text = f"{self._fmt(duration / effective_speed)} at {effective_speed:g}x"
        else:
            text = self._fmt(duration)

        self._duration_label.setText(text)
        self._duration_label.setVisible(True)
        self._duration_label.setCursor(
            Qt.ArrowCursor if is_1x else Qt.PointingHandCursor
        )

    def _set_meta_state(self, state: _MetaActionState):
        """Transitions to the given state and updates button appearance."""
        if self._unlock_timer is not None:
            self._unlock_timer.stop()
            self._unlock_timer = None

        self._meta_state = state

        if state == _MetaActionState.HIDDEN:
            self._meta_action_btn.setVisible(False)
            self._meta_action_btn.setIcon(QIcon())
        else:
            self._meta_action_btn.setVisible(True)
            self._meta_action_btn.setIconSize(QSize(16, 16))
            self._paint_meta_icon(hover=False)
        if state == _MetaActionState.UNLOCKED:
            self._unlock_timer = QTimer()
            self._unlock_timer.setSingleShot(True)
            self._unlock_timer.setInterval(2500)
            self._unlock_timer.timeout.connect(lambda: self._set_meta_state(_MetaActionState.HIDDEN))
            self._unlock_timer.start()
    def _update_finished_icon(self, finished: bool) -> None:
        self._is_finished = finished
        # The label is always visible (so it can receive hover even when empty),
        # but it only paints a glyph at rest when finished. Hover paints a dimmed
        # check in the not-finished case via _on_finished_hover.
        self._finished_label.setVisible(True)
        color = self._theme.get("accent", "#888888")
        if finished:
            self._finished_label.setPixmap(load_themed_icon("check.svg", color, 16, 0.7))
        else:
            self._finished_label.clear()

    def _on_finished_hover(self, hover: bool) -> None:
        # Don't fight a confirm-in-progress, and don't override the solid finished
        # glyph on hover-out. Only the NOT-finished resting state changes on hover:
        # reveal a dimmed check to advertise "click to mark finished".
        if self._confirming_finished or self._book_path is None:
            return
        color = self._theme.get("accent", "#888888")
        if self._is_finished:
            # subtle brighten on hover, restore on leave
            self._finished_label.setPixmap(load_themed_icon("check.svg", color, 16, 0.9 if hover else 0.7))
        else:
            if hover:
                self._finished_label.setPixmap(load_themed_icon("check.svg", color, 16, 0.30))
            else:
                self._finished_label.clear()

    def _on_finished_clicked(self) -> None:
        # Archived/excluded books are fully editable (metadata, cover, sessions) —
        # finished status is no exception, so no _is_archived guard here.
        if self._confirming_finished or self._book_path is None:
            return
        # Mutually exclusive with the remove-confirm (both overlay header labels).
        if self._confirming_remove:
            self._cancel_remove()
        self._confirming_finished = True
        self._confirm_finished_label.setText(
            "Confirm to mark unfinished" if self._is_finished else "Confirm to mark finished"
        )
        self._narrator_stack.setCurrentWidget(self._confirm_finished_container)
        color = self._theme.get("accent", "#888888")
        self._finished_label.setPixmap(load_themed_icon("check.svg", color, 16, 0.35))
        if self._finished_cancel_timer:
            self._finished_cancel_timer.stop()
        self._finished_cancel_timer = QTimer(self)
        self._finished_cancel_timer.setSingleShot(True)
        self._finished_cancel_timer.timeout.connect(self._cancel_finished_confirm)
        self._finished_cancel_timer.start(7000)

    def _on_confirm_finished(self) -> None:
        if not self._confirming_finished or self._book_path is None:
            return
        book_id = self._book_data.get('id')
        dsh = self.config.get_day_start_hour()
        if self._is_finished:
            # Toggle-off = status reset = clear ALL finished events (vs the banner
            # revert which deletes only the most recent). Manual finishes are
            # streak-invisible, so this only darkens days a playback-finish backed.
            if book_id is not None:
                self.db.clear_finished(book_id, dsh)
        else:
            # Manual finish: source='manual' so it sets status everywhere
            # (Finished tab / filter / icon) but does NOT touch the streak grid.
            self.db.write_book_event(self._book_path, 'finished', book_id=book_id,
                                     day_start_hour=dsh, source='manual')
        self._cancel_finished_confirm()
        self._refresh_stats()           # repaints this panel's finished icon + stats
        self.history_deleted.emit()      # fan-out: stats panel + library refresh (Finished tab/filter)

    def _cancel_finished_confirm(self) -> None:
        self._confirming_finished = False
        self._narrator_stack.setCurrentWidget(self._narrator_label)
        if self._finished_cancel_timer:
            self._finished_cancel_timer.stop()
            self._finished_cancel_timer = None
        # Restore the resting glyph (solid if finished, empty if not).
        self._update_finished_icon(self._is_finished)

    def _on_meta_action_clicked(self):
        """Handles metadata action button click based on current state."""
        if self._meta_state == _MetaActionState.DIRTY:
            self._on_inline_save()
        elif self._meta_state == _MetaActionState.LOCKED:
            if self._lock_held():
                self._log_meta("lock click ignored: the notice is waiting")
                return
            if self._editing:
                # The lock shows mid-edit once the text matches the original again; it sits
                # where the save icon was, so a click meant for saving must not unlock.
                self._log_meta("lock click ignored: editing")
                return
            if (time.monotonic() - self._last_save_at
                    < QApplication.doubleClickInterval() / 1000):
                # A double-click on the save icon: its second click lands on the lock that
                # the save just showed (the cause of Pryme's lost lock and notice).
                self._log_meta("lock click ignored: right after a save")
                return
            for key in self._locks:
                self._locks[key] = False
            self.db.set_metadata_locks(self._book_path, False)
            self.db.settle_tag_notice(self._book_path)
            self._log_meta("unlocked by the lock icon")
            self._refresh_file_notice(trigger="unlock")
            self._set_meta_state(_MetaActionState.UNLOCKED)

    def _toggle_duration(self):
        duration = self._book_data.get('duration') or 0.0
        speed = self.config.get_book_speed(self._book_id)
        if speed is None:
            speed = self.config.get_default_speed()
        is_1x = speed is None or abs(speed - 1.0) < 1e-9
        if not duration or is_1x:
            return
        self._duration_show_adjusted = not self._duration_show_adjusted
        self._update_duration_label()

    def showEvent(self, event):
        super().showEvent(event)
        QApplication.instance().installEventFilter(self)

    def hideEvent(self, event):
        QApplication.instance().removeEventFilter(self)
        if self._editing:
            self._exit_edit_mode(save=False)
        # Closing shows Pryme's version again (the notice itself stays until answered).
        if self._notice_fade is not None:
            self._notice_fade.stop()
            self._end_notice_fade()
        self._reset_file_view()
        self._cancel_remove()
        self._cancel_finished_confirm()
        self._dismiss_history_confirm()
        self._clear_history_selection()
        self._clear_tag_chip_selection()
        super().hideEvent(event)

    _COVER_FIT_KEYS = {
        Qt.Key.Key_F: "fit", Qt.Key.Key_T: "top",
        Qt.Key.Key_S: "stretch", Qt.Key.Key_C: "crop",
    }

    def keyPressEvent(self, event: QKeyEvent):
        """Book Detail's own key lane — same shape as ChapterList/StatsPanel: the panel holds
        real Qt focus while open (PanelManager._claim_panel_focus, no panel_key), so this is
        where Left/Right/F/Del/K/Space/Enter live. Tab/Backtab/Escape stay entirely in
        eventFilter (untouched) — this method is never reached for those (event filters run
        before a widget's own keyPressEvent).

        Reached DURING editing too, for any key the focused QLineEdit itself doesn't
        natively consume — confirmed live (2026-07-12): a single-line QLineEdit has no native
        handling for Up/Down, so it leaves the event unaccepted and Qt propagates it here,
        same mechanism already documented for Left/Right/Del bubbling out of an unfocused
        field. (An earlier version of this docstring claimed editing fully shields this
        method — that was wrong specifically for Up/Down, which is why History's Up/Down row
        nav was firing while editing metadata.) Handled explicitly below: while editing,
        Up/Down cycle metadata fields (the exact _cycle_metadata_field Tab/Shift-Tab already
        use) instead of falling through to a tab-local meaning like History row selection.
        Left/Right/Del/letters/Enter are NOT re-handled here — QLineEdit already owns and
        correctly consumes all of those itself (cursor movement, delete-char,
        typing, returnPressed->_on_inline_save), so re-intercepting them would fight or
        duplicate that native behavior; this method must fall through to super() for
        everything else while editing.

        Dispatch order when NOT editing is deliberate: tab-LOCAL meanings (History's row nav,
        Cover's thumbnail nav/fit-mode keys) are checked BEFORE the top-level meanings
        (F=finished-toggle, Del/X=remove, K=lock), so e.g. Cover-tab F (fit mode) wins over
        top-level F while that tab is active — same 'more specific handler gets first-and-final
        say' precedent as the focus-ownership fix between panels, applied within one panel's
        own dispatch here.
        """
        key = event.key()

        # ANY key other than Space/Enter/Return, while a top-level confirm is armed, must
        # dismiss JUST that confirm and swallow the press — pure dismiss, not also whatever
        # the key would otherwise do (e.g. Left/Right must not ALSO cycle tabs on the same
        # press). Live design ask, app-wide, 2026-09-09: matches Tags' delete-tag confirm
        # (tag_manager.py's _handle_tag_detail_keys), the one pre-existing site in this app
        # that already did this — every other site (including these two, before this change)
        # let a nav key act normally while the confirm stayed visibly armed underneath,
        # unrelated and untouched. Checked FIRST, ahead of the _editing/tab-cycle/History/
        # Cover dispatch below: an armed top-level confirm is panel-wide state that should
        # win regardless of what else might technically also be true (editing a field while
        # Remove/Finished happens to be armed is not a state this panel's own code produces
        # today — see _on_finished_clicked's mutual-exclusion with _confirming_remove — but
        # this ordering is correct defensively either way, not just for the reachable case).
        # History/Cover-tab-local confirms (_delete_history_confirm_label,
        # _confirming_history_row) are handled separately, inside _history_key_event/
        # _cover_key_event themselves, since they only apply on their own tab and already run
        # ahead of top-level key meanings in the dispatch below.
        if key not in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if self._confirming_finished:
                self._cancel_finished_confirm()
                return
            if self._confirming_remove:
                self._cancel_remove()
                return

        if self._editing:
            if key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
                self._cycle_metadata_field(backward=(key == Qt.Key.Key_Up))
                return
            super().keyPressEvent(event)
            return

        # P = the cover's play button, on every tab: no tab-local handler claims P, and the
        # armed-confirm dismiss above runs first, so a confirm can never turn into a book
        # switch. Space was rejected for this (2026-11-09): it falls through to here only when
        # nothing claims it, so a confirm that timed out a moment before the press would load
        # the book instead of no-op, and its meaning would depend on the tab and selection.
        if key == Qt.Key.Key_P:
            if not event.isAutoRepeat():
                self._on_play_clicked()
            return

        # Tags is checked BEFORE the top-level Left/Right tab-cycle below — it is the only
        # tab whose own local handling needs Left/Right for something other than switching
        # tabs (moving the keyboard cursor within the tag chip grid). History/Cover never
        # needed this: neither claims Left/Right in its own _key_event, so checking them
        # AFTER the tab-cycle (their original position, unchanged) never conflicted.
        if self._on_tags_tab():
            if self._tag_chip_key_event(key):
                return

        if key in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            self._cycle_tab(-1 if key == Qt.Key.Key_Left else 1)
            return

        if self._on_history_tab():
            if self._history_key_event(key):
                return
        elif self._on_cover_tab():
            if self._cover_key_event(key):
                return

        if key == Qt.Key.Key_F:
            # Reaching here means Cover tab did NOT claim F (either a different tab is active,
            # or Cover has no selection) — top-level F always means finished-toggle.
            # _on_finished_clicked() already no-ops correctly with no book loaded.
            self._on_finished_clicked()
            return
        if key in (Qt.Key.Key_Delete, Qt.Key.Key_X):
            self._on_remove_clicked()
            return
        if key == Qt.Key.Key_K:
            if self._meta_action_btn.isVisible():
                self._on_meta_action_clicked()
            return
        if key in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if self._confirming_finished:
                self._on_confirm_finished()
                return
            if self._confirming_remove:
                self._on_confirm_remove()
                return
            # Nothing armed and no tab-local claim (History/Cover already returned above if
            # they had one) — explicit no-op, falls through to super() below.

        super().keyPressEvent(event)

    def _cycle_tab(self, direction: int):
        """Left/Right: cycles Stats -> History -> Tags -> Cover -> EQ, wrapping both ways. Reuses
        QTabWidget.setCurrentIndex — the exact mechanism a mouse click on a tab header already
        triggers (currentChanged -> _on_tab_changed fires identically either way)."""
        count = self.tabs.count()
        if count == 0:
            return
        self.tabs.setCurrentIndex((self.tabs.currentIndex() + direction) % count)

    def _history_key_event(self, key) -> bool:
        """History-tab-local key handling. Returns True if the key was claimed here (caller
        must not also apply a top-level meaning to the same press)."""
        # ANY key other than Space/Enter/Return, while either History-tab-local confirm is
        # armed, must dismiss it and swallow the press — same app-wide rule as the top-level
        # confirms in keyPressEvent (see that method's own comment for the full rationale).
        # Checked FIRST, ahead of both Up/Down row-nav and Delete below: before this, Up/Down
        # freely moved the keyboard-hover cursor among the OTHER rows while an armed
        # "Delete this session?" (or the bulk "delete all history") stayed visibly armed and
        # completely untouched underneath — confirmed live-audit 2026-09-09, not assumed.
        # Both states are checked (not just one) since they CAN be armed simultaneously in
        # this codebase today (a pre-existing gap, not introduced here): arming the bulk
        # delete-all-history confirm does not itself prevent also arming a per-row delete via
        # Delete/X — see that branch below, which has no mutual-exclusion guard against this
        # one either. Dismissing both here means a stray nav key always fully clears the tab
        # back to a clean state, regardless of which combination got armed.
        if key not in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            claimed = False
            if self._delete_history_confirm_label.isVisible():
                self._cancel_delete_history()
                claimed = True
            if self._confirming_history_row is not None:
                self._dismiss_history_confirm()
                claimed = True
            if claimed:
                return True
        if key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            self._move_history_selection(-1 if key == Qt.Key.Key_Up else 1)
            return True
        if key == Qt.Key.Key_Delete or key == Qt.Key.Key_X:
            if 0 <= self._history_selected_index < len(self._history_rows):
                self._history_rows[self._history_selected_index]._on_trash_clicked()
                return True
            # No row highlighted (added 2026-09-09, live design ask): "Delete listening
            # history" was previously unreachable by keyboard at all — Up at row 0 used to
            # just clamp/no-op (see _move_history_selection), so there was no state where a
            # row WASN'T selected once you'd entered the list, and Delete with nothing
            # selected did nothing. Now that Up-at-row-0 deselects back to -1 (see below),
            # this is the natural landing spot for the same action Del/X performs
            # everywhere else in this panel — arm the SAME confirmation the button's own
            # click already does (_on_delete_book_stats), not a separate path. Guarded on
            # the button's own visibility (mirrors _populate_history's has_history gate —
            # _on_delete_book_stats itself has no internal guard, since normally only a
            # visible, clickable button could ever reach it) and on nothing already being
            # armed, so a stray Delete while the confirm is already showing doesn't
            # re-trigger _position_delete_history_confirm() pointlessly.
            if (self._delete_history_btn.isVisible()
                    and not self._delete_history_confirm_label.isVisible()):
                self._on_delete_book_stats()
            return True
        if key in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            row = self._confirming_history_row
            if row is not None:
                row._on_confirm_clicked()
                return True
            return False  # nothing armed — let the top-level Space/Enter no-op apply
        return False

    def _move_history_selection(self, direction: int):
        """Up/Down: moves keyboard row selection by one, clamped (no wrap) — EXCEPT Up at row 0,
        which deselects back to "no row highlighted" (-1) rather than clamping in place. Reuses
        _HistoryRow.set_keyboard_selected — the SAME _slide_overlay/_state transition real
        mouse hover uses, so the visual is identical to hovering that row with the mouse (per
        spec: 'hover styling animates an X on the right side, this will be the indicator').

        The Up-at-row-0-deselects behavior was added 2026-09-09 (live design ask, alongside the
        Delete-key support in _history_key_event): with no row ever deselectable once the list
        had been entered, Delete had no reachable path to "Delete listening history" — arming it
        needs a state where NO row is selected, and Up at the top is the natural, low-friction
        way to reach that state without leaving the tab. Down at the LAST row still clamps in
        place — deliberately asymmetric: unlike Stats' Day/Week/Month row list (which has an
        outer tab bar to hand off to on Up-at-first-row), this panel has nowhere further "up"
        that a deselect-then-exit two-step would usefully reach — Book Detail's whole panel
        already holds real Qt focus at all times, and Left/Right already cycles tabs regardless
        of row-selection state (see keyPressEvent's dispatch order) — so deselecting IS the
        full return-to-tab-level behavior here, not a first step toward a separate target."""
        n = len(self._history_rows)
        if n == 0:
            return
        if self._history_selected_index == -1:
            new_index = 0
        elif self._history_selected_index == 0 and direction < 0:
            new_index = -1
        else:
            new_index = self._history_selected_index + direction
        if not (-1 <= new_index < n):
            return
        if 0 <= self._history_selected_index < n:
            self._history_rows[self._history_selected_index].set_keyboard_selected(False)
        if new_index == -1:
            self._history_selected_index = -1
            return
        # Also clear any row the real mouse is currently hovering, if it's not the new
        # target — _history_selected_index only tracks KEYBOARD selection, so a row the
        # mouse is resting on (never touched _history_selected_index at all) would
        # otherwise keep showing its own X alongside the new keyboard selection. Mirrors
        # _on_history_hover_entered's clear in the opposite direction (mouse takes over
        # from keyboard); this is keyboard taking over from mouse. Uses
        # force_idle_from_hover, NOT set_keyboard_selected(False) — an arrow press doesn't
        # move the cursor, so the row the mouse is resting on stays underMouse()==True the
        # whole time, and set_keyboard_selected(False)'s guard would refuse to clear it.
        # Reported live, 2026-08-12, right after the hover_entered fix — this reverse
        # direction was missed, and the first fix attempt reused the wrong method here.
        for row in self._history_rows:
            if row is not self._history_rows[new_index] and row._state == 'hover':
                row.force_idle_from_hover()
        self._history_selected_index = new_index
        self._history_rows[new_index].set_keyboard_selected(True)
        self._history_scroll.scroll_to_row(self._history_rows[new_index])

    def _cover_key_event(self, key) -> bool:
        """Cover-tab-local key handling. Returns True if the key was claimed here (caller
        must not also apply a top-level meaning — this is what makes Cover-tab F win over the
        top-level finished-toggle F while this tab is active)."""
        if key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            self._cover_panel.select_adjacent(-1 if key == Qt.Key.Key_Up else 1)
            return True
        if key in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if self._cover_panel.has_selection():
                self._cover_panel.activate_selected()
            return True
        if key == Qt.Key.Key_Delete or key == Qt.Key.Key_X:
            if self._cover_panel.has_selection():
                self._cover_panel.delete_selected()
            return True
        fit_key = self._COVER_FIT_KEYS.get(key)
        if fit_key is not None:
            if self._cover_panel.has_selection():
                self._cover_panel.click_fit_button(fit_key)
            return True
        return False

    def _ensure_panel_owns_focus(self):
        """General safety net, called at the top of eventFilter on every KeyPress while this
        panel is open: if real Qt focus has drifted to None or outside this panel's widget
        tree, reclaim it before the key is processed.

        This class of bug hit multiple times live (2026-07-12): several widgets a user can
        mouse-click hold real Qt focus (QPushButton/QToolButton/QLineEdit — plain QLabel-based
        widgets like _ClickableLabel are NOT focusable and are not a risk), and Qt does NOT
        reliably reassign focus to this panel when that widget is later hidden, disabled, or
        deleted (a confirm-armed button hiding itself, a widget rebuild after add/remove/
        delete, a metadata field going read-only). Once focus drops to None, MainWindow.
        _focus_allows_global_shortcuts() reads 'nothing panel-local has focus' and the GLOBAL
        dispatcher fires instead of this panel's own keyPressEvent — arrow keys silently
        change volume/seek instead of navigating tabs/rows/covers, and since some global
        handlers (handle_rewind/handle_forward) call hide_all_panels() unconditionally, the
        whole panel can silently close.

        Individual known-risk sites (_clear_tag_input, _exit_edit_mode, _rebuild_tag_chips,
        the History per-row delete) ALSO reclaim focus directly at the point of loss — this
        method is defense-in-depth for any other site (found or not-yet-found) that shares the
        same shape, so a future rebuild/hide/delete elsewhere in this panel can't silently
        reintroduce the bug. Cheap and safe to call on every keypress: setFocus() on an
        already-focused widget is a no-op, and this never steals focus from a genuinely
        focused child (isAncestorOf covers that case).

        MUST decline while the tag-add field's QCompleter popup is active (2026-09-18) — same
        underlying fact as BookDetailPanel's/TagManagerWidget's `safe`-allowlist gotcha for their
        own popups (see CLAUDE.md's "Keyboard focus ownership" section, consequence 5): a
        completer's popup is a genuine top-level `Qt.WindowType.Popup` window, never a descendant
        of this panel, so `isAncestorOf` reads it as 'outside' exactly like it reads any other
        popup — without this guard, this method (running on every keypress) would fight the
        popup for focus while the user arrows through it. `QApplication.activePopupWidget()` is
        the direct Qt API for "is some popup currently active," checked the same way the
        modal-dialog guard above checks `activeModalWidget()`.

        NOTE: this guard alone did NOT fix the "Down-arrow selecting immediately" bug reported
        the same session — added on a plausible-but-unconfirmed theory, then live-tested and
        found to make no difference. The real cause was in `_on_tag_input_changed`/
        `_do_tag_suggestions` (see that method's own docstring) — a debounced re-query treating
        the completer's own arrow-key inline-preview text as genuine typing. This guard is kept
        because it is still independently correct (the same shape as the modal-dialog case right
        above it), not because it turned out to be the fix."""
        if QApplication.activePopupWidget() is not None:
            return
        focus = QApplication.focusWidget()
        if focus is None or not self.isAncestorOf(focus):
            self.setFocus(Qt.FocusReason.OtherFocusReason)

    def eventFilter(self, obj, event):
        # Cached once: this filter is installed on the whole QApplication (showEvent/
        # hideEvent), so it runs on every Qt event app-wide while Book Detail is open. The
        # branches below used to call event.type() independently up to 11 times each —
        # confirmed via live cProfile capture (FABULOR_BOOKDETAIL_PROFILE) to average ~51ms
        # cumulative per single open, one of the two largest contributors to this panel's
        # ~100ms premium over every other panel's open cost (TODO.md, "Book Detail open
        # cost", 2026-09-22). event.type() is a plain read with no side effects, so caching
        # it once here and comparing against the local everywhere below is behavior-
        # identical — pure refactor.
        etype = event.type()
        # Get out of the way entirely while a modal dialog (e.g. the Cover tab's "+" ->
        # QFileDialog.getOpenFileName) is on top. This filter is installed on the whole
        # QApplication (showEvent/hideEvent), so without this guard it intercepts EVERY key
        # event app-wide, including ones meant for the modal dialog — confirmed live,
        # 2026-07-12: pressing Escape while the file dialog was open closed BookDetailPanel
        # first (this filter's Escape branch ran before the dialog's own native Escape-to-
        # cancel got a chance), leaving the dialog open; a SECOND Escape was needed to
        # actually cancel it — backwards from the expected order. _ensure_panel_owns_focus()
        # had the same shape of bug: it would fight to steal focus back to the panel on every
        # keystroke while the dialog had it, since the dialog's internal widgets aren't
        # descendants of this panel (isAncestorOf returns False for a separate top-level
        # window). QApplication.activeModalWidget() is the correct check — it's set to the
        # dialog itself while ANY modal dialog anywhere in the app is up, not just ones this
        # panel opened, so this also protects against any other modal a future feature adds.
        if (etype == QEvent.Type.KeyPress
                and QApplication.activeModalWidget() is not None):
            return False

        if etype == QEvent.Type.KeyPress:
            self._ensure_panel_owns_focus()

        if obj is self._remove_btn:
            if not self._confirming_remove:
                if etype == QEvent.Type.Enter:
                    self._update_remove_btn_icon(hover=True)
                elif etype == QEvent.Type.Leave:
                    self._update_remove_btn_icon(hover=False)
            return False

        if obj is self._meta_action_btn:
            if etype == QEvent.Type.Enter:
                self._on_meta_action_hover(hover=True)
            elif etype == QEvent.Type.Leave:
                self._on_meta_action_hover(hover=False)
            return False

        if obj is self._finished_label:
            if etype == QEvent.Type.Enter:
                self._on_finished_hover(hover=True)
            elif etype == QEvent.Type.Leave:
                self._on_finished_hover(hover=False)
            return False

        if (etype == QEvent.Type.KeyPress
                and event.key() in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab)):
            # ALWAYS consume Tab while this panel is open, on EVERY tab, in EVERY case below.
            # This panel overlays the library, but active_full_panel() reports "library"
            # (library is checked first in the priority chain, and both are visible) — so if Tab
            # reached MainWindow's _handle_tab_escape it would route to the library's search
            # field UNDERNEATH the detail panel (and from there arrows could change the library
            # view — a genuinely bad leak, worse than any missing in-panel Tab feature). Handling
            # every Tab locally and returning True seals that leak on all tabs: this filter runs
            # before MainWindow's, per QApplication reverse-install order.
            #
            # Checked FIRST, ahead of every branch below (added 2026-09-09 — live-reported gap:
            # "Stats > History > Delete listening history and Delete this session: Tab is not
            # swallowed"): Tab is entirely handled HERE, in eventFilter, which runs before
            # keyPressEvent ever sees the key — so keyPressEvent's own top-level swallow-and-
            # dismiss check (added earlier this same session) can never catch Tab; it was only
            # ever reachable for a key that actually makes it to keyPressEvent. Same root cause
            # as the Tags-panel Tab gap fixed earlier the same session (tag_manager.py's
            # _handle_tag_detail_keys) — a key handled by a DIFFERENT, earlier-running dispatch
            # path bypasses a swallow check placed in the wrong one. Covers all four confirms
            # (two top-level, two History-tab-local) in this ONE place, since Tab's branch runs
            # regardless of which tab is active — without this, Tab while "Delete listening
            # history"/a per-row "Delete this session?" was armed silently entered metadata
            # edit mode (_on_info_tab() below) with the confirmation left visibly armed.
            if self._confirming_remove or self._confirming_finished:
                if self._confirming_finished:
                    self._cancel_finished_confirm()
                if self._confirming_remove:
                    self._cancel_remove()
                return True
            if self._delete_history_confirm_label.isVisible() or self._confirming_history_row is not None:
                if self._delete_history_confirm_label.isVisible():
                    self._cancel_delete_history()
                if self._confirming_history_row is not None:
                    self._dismiss_history_confirm()
                return True
            backward = (event.key() == Qt.Key.Key_Backtab
                        or bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier))
            if self._editing:
                # Editing metadata: cycle the four header fields (title→author→narrator→year),
                # wrapping. Safe to do here precisely because it's consumed — it can never leak.
                self._cycle_metadata_field(backward)
            elif self._on_tags_tab():
                # Tags tab: two-state toggle between the tag-add field and "nothing focused"
                # (mirrors the library's search↔nothing cycle). Into the field it focuses; out of
                # it, it clears + drops focus — the SAME gesture as Escape (an add field has no
                # prior value to revert to). The input is hidden at the 5-tag limit, so focus it
                # only when actually shown.
                if self._tag_input.hasFocus():
                    self._clear_tag_input()
                elif self._tag_input_widget.isVisible():
                    self._tag_input.setFocus(Qt.FocusReason.TabFocusReason)
            elif self._on_info_tab():
                # Stats / History (the read-only info tabs): Tab ENTERS metadata edit mode —
                # they have no interactive body content of their own, so Tab binds to the shared
                # header. _enter_edit_mode focuses the title; further Tabs then cycle the fields
                # (the _editing branch above). Not on Cover (its own thumbnails/fit controls own
                # Tab's context) nor Tags (the input toggle above). No archived-book guard here,
                # matching the existing click-to-edit path (_on_field_click) which also enters
                # edit mode regardless of archived state — only the save/lock action button is
                # hidden for archived books, not edit mode itself.
                self._enter_edit_mode()
            # else: consumed no-op — nothing to cycle, but still must not leak to the library.
            return True

        if etype == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape:
            # Priority order — one Escape does exactly one thing, panel-close last:
            #   0. Any of the four confirmations armed (remove / mark finished-unfinished /
            #      bulk delete-history / per-row delete-session) → disarm it, panel stays open.
            #      Mirrors the mouse-driven "click X instead of the confirm label" cancel path —
            #      the rationale being that a user reaching for Escape after arming one of these
            #      almost always means "actually, never mind," not "close the whole panel."
            #      Added 2026-07-12 after live feedback that Escape had no way to back out of an
            #      armed confirmation via keyboard (only an outside click or the 7s timer could).
            #      Checked first, ahead of tag-input/editing, since a confirmation can be armed
            #      independently of either of those states.
            #   1. Tag input focused → clear it + drop focus, panel stays open. The tag field's
            #      analog to metadata's revert-on-Escape: there's no prior value to revert to
            #      (it's an add field), so "revert" just means clear. Without this, Escape while
            #      typing a tag fell straight through to the close branch, dismissing the panel
            #      immediately AND leaving the half-typed text to persist to the next open.
            #   2. Editing metadata → cancel the edit, panel stays open.
            #   3. None of the above → close the panel via the sole close path.
            # These are mutually exclusive in practice (arming a confirmation cancels the others
            # per their own arm methods; editing and tag-input-focus can't co-occur), so one
            # Escape can never do two of these at once.
            if self._confirming_remove:
                self._cancel_remove()
            elif self._confirming_finished:
                self._cancel_finished_confirm()
            elif self._delete_history_confirm_label.isVisible():
                self._cancel_delete_history()
            elif self._confirming_history_row is not None:
                self._dismiss_history_confirm()
            elif self._tag_input.hasFocus():
                self._clear_tag_input()
            elif self._editing:
                self._exit_edit_mode(save=False)
            else:
                self._on_close_clicked()
            return True

        if etype == QEvent.Type.MouseButtonPress:
            from PySide6.QtCore import QRect
            gpos = event.globalPosition().toPoint()

            def hits(w):
                return w.isVisible() and QRect(
                    w.mapToGlobal(w.rect().topLeft()),
                    w.mapToGlobal(w.rect().bottomRight())
                ).contains(gpos)

            if self._confirming_remove:
                confirm_safe = (self._confirm_remove_label, self._remove_btn)
                if not any(hits(w) for w in confirm_safe):
                    self._cancel_remove()

            if self._confirming_finished:
                fin_safe = (self._confirm_finished_label, self._finished_label)
                if not any(hits(w) for w in fin_safe):
                    self._cancel_finished_confirm()

            if self._delete_history_confirm_label.isVisible():
                if not hits(self._delete_history_confirm_label) and not hits(self._delete_history_btn):
                    self._cancel_delete_history()

            if self._confirming_history_row is not None:
                if not hits(self._confirming_history_row):
                    self._dismiss_history_confirm()

            if self._editing:
                # _ctx_menu belongs here: it is the Cut/Copy/Paste menu for these very fields,
                # so clicking it is emphatically not "clicking outside the editor". Without it,
                # pressing Cut ran _exit_edit_mode(save=False) FIRST — setting every field
                # readOnly and clearing the selection — so the button's own handler then called
                # cut() on a read-only field with nothing selected, a silent no-op. Measured
                # 2026-07-30: MENU-OPEN logged readOnly=False hasSel=True, and 0.8s later the
                # same field reached ICON-CUT PRE as readOnly=True hasSel=False. Intermittent
                # because it is a race between this filter and the button's clicked signal,
                # which is why the icon sometimes worked. hits() is global-coordinate based, so
                # it covers a top-level popup like this one correctly.
                safe = (self._title_label, self._author_label,
                        self._narrator_label, self._year_label, self._meta_action_btn,
                        self._close_btn, self._ctx_menu)
                if not any(hits(w) for w in safe):
                    self._exit_edit_mode(save=False)

        return super().eventFilter(obj, event)

    def _dismiss_history_confirm(self):
        if self._confirming_history_row is not None:
            self._confirming_history_row.dismiss_confirmation()
            self._confirming_history_row = None

    def _clear_history_selection(self):
        """Clears keyboard row selection in the History tab, same shape as
        _dismiss_history_confirm — reset from hideEvent, leaving the History tab, and a full
        _populate_history rebuild (see _history_selected_index's declaration for why there's
        no single choke point covering all three)."""
        if 0 <= self._history_selected_index < len(self._history_rows):
            self._history_rows[self._history_selected_index].set_keyboard_selected(False)
        self._history_selected_index = -1

    def _tag_chips(self) -> list:
        """The current tag chips in grid order, read live off the FlowLayout — same "derive
        from the live layout, no separate list to keep in sync" approach panels.py's
        settings_tab_button_rows() uses for button rows."""
        return [self._tag_chip_layout.itemAt(i).widget()
                for i in range(self._tag_chip_layout.count())]

    def _clear_tag_chip_selection(self):
        """Clears keyboard chip selection in the Tags tab, same shape as
        _clear_history_selection — reset from hideEvent, leaving the Tags tab, and a full
        _rebuild_tag_chips rebuild (see _tag_chip_selected_index's declaration). Also clears
        "Tag management"'s own keyboard-cursor state — the two are mutually exclusive
        virtual-cursor positions on this tab (see _tag_manager_kbd_selected's own comment),
        so anything that resets one resets both. _enter_tag_manager_from_grid calls this
        FIRST and then sets the manager flag True immediately after, so this clearing it is
        harmless there — it's the other three callers (hideEvent, tab-change, rebuild) that
        actually need it."""
        chips = self._tag_chips()
        if 0 <= self._tag_chip_selected_index < len(chips):
            chips[self._tag_chip_selected_index].set_keyboard_selected(False)
        self._tag_chip_selected_index = -1
        self._set_tag_manager_kbd_selected(False)

    def _on_tab_changed(self):
        if self._editing:
            self._exit_edit_mode(save=False)
        # History tab is index 1; leaving it dismisses any armed confirmation
        if self.tabs.currentIndex() != 1:
            self._dismiss_history_confirm()
            self._clear_history_selection()
        if not self._on_tags_tab():
            self._clear_tag_chip_selection()

    def _on_field_click(self, event, field):
        QLineEdit.mousePressEvent(field, event)
        # Enter editing on the field that was actually clicked. Without focus_field this
        # always jumped to the title, throwing away both the field the user picked and the
        # caret position the click above had just set.
        self._enter_edit_mode(focus_field=field)

    def _enter_edit_mode(self, focus_field=None):
        """focus_field: which field receives focus once editing starts. Defaults to the title,
        which is right for Tab/keyboard entry (start at the first field) but wrong for a click
        — a click has already said which field the user wants."""
        if self._editing:
            return
        # Editing starts from Pryme's version: switch back first if the file's is showing.
        if self._file_shown:
            self._reset_file_view()
        self._editing = True
        self._pre_edit_meta_state = self._meta_state
        # What the file said when editing began, and whether a re-read came in since: a
        # save then takes the unedited fields from the database and raises the notice for an
        # edited field the file changed meanwhile (round I item 1).
        self._edit_file_values = self.db.get_file_values(self._book_path)
        self._reread_during_edit = False
        self._orig_title    = self._title_label.text()
        self._orig_author   = self._author_label.text()
        self._orig_narrator = self._narrator_label.text()
        self._orig_year     = self._year_label.text()
        target = focus_field or self._title_label
        for field in (self._title_label, self._author_label,
                      self._narrator_label, self._year_label):
            field.setReadOnly(False)
            field.setCursor(Qt.CursorShape.IBeamCursor)
            # Don't reset the caret on the field being entered by click — mousePressEvent has
            # already placed it where the user clicked, and setCursorPosition(0) would send it
            # back to the start (and drop any selection a drag had just made).
            if field is not target:
                field.setCursorPosition(0)
        target.setFocus()

    def _on_meta_action_hover(self, hover: bool):
        """Updates button opacity on hover."""
        self._paint_meta_icon(hover)

    _META_ICONS = {_MetaActionState.DIRTY: "save.svg", _MetaActionState.LOCKED: "lock.svg",
                   _MetaActionState.UNLOCKED: "lock-open.svg"}
    _LOCK_HELD_OPACITY = 0.3

    def _log_meta(self, trigger: str) -> None:
        """Every change to the locks or the notice, with what caused it (round F item 1:
        Pryme once lost both after an author edit; the log says how if it happens again)."""
        locked = [f for f, v in (getattr(self, '_locks', None) or {}).items() if v]
        notice = sorted(getattr(self, '_file_values', None) or {})
        logger.warning(f"[META-LOCKS] {self._book_path}: {trigger}; locked={locked} "
                       f"notice={notice}")

    def _lock_held(self) -> bool:
        """The lock icon does nothing while the file-details notice waits: unlocking would
        let the next read replace Pryme's values without asking (round F item 1). The notice's
        own buttons answer it. The save icon is never held."""
        return (getattr(self, "_meta_state", None) == _MetaActionState.LOCKED
                and bool(getattr(self, '_file_values', None)))

    def _paint_meta_icon(self, hover: bool = False) -> None:
        name = self._META_ICONS.get(getattr(self, "_meta_state", None))
        if name is None:
            return
        held = self._lock_held()
        opacity = self._LOCK_HELD_OPACITY if held else (1.0 if hover else 0.70)
        color = self._theme.get("accent", "#888888")
        self._meta_action_btn.setIcon(QIcon(load_themed_icon(name, color, 16, opacity)))
        self._meta_action_btn.setCursor(Qt.CursorShape.ArrowCursor if held
                                        else Qt.CursorShape.PointingHandCursor)

    def _check_dirty(self):
        if not self._editing:
            return
        dirty = (
            self._title_label.text()    != self._orig_title    or
            self._author_label.text()   != self._orig_author   or
            self._narrator_label.text() != self._orig_narrator or
            self._year_label.text()     != self._orig_year
        )
        if dirty:
            self._set_meta_state(_MetaActionState.DIRTY)
        else:
            if any(self._locks.values()):
                self._set_meta_state(_MetaActionState.LOCKED)
            else:
                self._set_meta_state(_MetaActionState.HIDDEN)

    def _exit_edit_mode(self, save: bool):
        if not self._editing:
            return
        self._editing = False
        for field in (self._title_label, self._author_label,
                      self._narrator_label, self._year_label):
            field.setReadOnly(True)
            field.setCursor(Qt.CursorShape.IBeamCursor)
        if save:
            self._commit_inline_save()
        else:
            self._sync_header_from_fields()
            if self._pre_edit_meta_state is not None:
                self._set_meta_state(self._pre_edit_meta_state)
            if getattr(self, '_reread_during_edit', False):
                self._reread_during_edit = False
                self.on_book_reread(self._book_path)     # what arrived while editing
        # setReadOnly(True) does NOT clear Qt focus — whichever field was being edited can
        # still hold real focus after this, leaving MainWindow's dispatcher gate open to
        # global shortcuts instead of this panel's own keyPressEvent (same class of bug fixed
        # in _clear_tag_input above — see its comment for the full mechanism). Reclaim focus
        # for the panel unconditionally; harmless no-op if focus was already elsewhere.
        self.setFocus(Qt.FocusReason.OtherFocusReason)
        # An edit that made a field equal to the file's value drops it from the notice.
        if getattr(self, '_file_values', None) is not None:
            # A save may have dropped fields from the notice (settle_tag_notice), and a
            # re-read may have changed it while a field was being edited.
            self._refresh_file_notice(trigger="saved" if save else "edit cancelled")

    def _on_inline_save(self):
        self._exit_edit_mode(save=True)

    def _commit_inline_save(self):
        typed = {'title': self._title_label.text().strip(),
                 'author': self._author_label.text().strip(),
                 'narrator': self._narrator_label.text().strip(),
                 'year': self._year_label.text().strip()}
        orig = {'title': self._orig_title, 'author': self._orig_author,
                'narrator': self._orig_narrator, 'year': self._orig_year}
        changed = [f for f in typed if typed[f] != orig[f]]
        if changed:
            # Any saved change locks the whole book (Pryme, round G): title, author,
            # narrator and year together, so no field keeps following the file.
            for f in self._locks:
                self._locks[f] = True

        # Only the fields Pryme changed are his; the others are taken from the database as
        # it is now, so a re-read that came in during the edit isn't written over (round I).
        book = self.db.get_book(self._book_path)
        if book is not None:
            now = {'title': book.title or '', 'author': book.author or '',
                   'narrator': book.narrator or '',
                   'year': str(book.year) if book.year is not None else ''}
        else:
            now = typed
        values = {f: typed[f] if f in changed else now[f] for f in typed}
        # Fields whose file value changed while he was editing them: his text wins, and the
        # notice offers the file's value. A notice he could see when he started editing a
        # field is answered by the edit, as before.
        before = getattr(self, '_edit_file_values', None) or {}
        file_now = self.db.get_file_values(self._book_path)
        moved = {f for f in typed if file_now.get(f) != before.get(f)}
        answered = [f for f in changed if f not in moved]
        offered = [f for f in changed if f in moved and file_now.get(f) is not None
                   and str(file_now[f]) != values[f]]

        year_int = parse_year(values['year'])
        self._last_save_at = time.monotonic()
        if self.db.update_book_metadata(self._book_path, values['title'], values['author'],
                                        values['narrator'], values['year']):
            self.db.set_metadata_locks(self._book_path, any(self._locks.values()))
            self.db.clear_tag_notice_fields(self._book_path, answered)
            self.db.raise_tag_notice_fields(self._book_path, offered)
            self.db.settle_tag_notice(self._book_path)
            self._log_meta(f"saved an edit of {', '.join(changed) or 'nothing'}"
                           + (f"; the file changed {', '.join(offered)} meanwhile"
                              if offered else ""))
            self._book_data.update({
                'title': values['title'], 'author': values['author'],
                'narrator': values['narrator'], 'year': year_int
            })
            self.metadata_saved.emit(self._book_data.get('id'), values['title'],
                                     values['author'], values['narrator'], year_int)
            if any(self._locks.values()):
                self._set_meta_state(_MetaActionState.LOCKED)
            else:
                self._set_meta_state(_MetaActionState.HIDDEN)
        self._reread_during_edit = False
        self._sync_header_from_fields()

    def _on_close_clicked(self):
        if self._editing:
            self._exit_edit_mode(save=False)
        self._cancel_remove()
        self.close_requested.emit()

    def _refresh_stats(self, rebuild_history: bool = True):
        if not self._book_path:
            return
        day_start = self.config.get_day_start_hour()
        stats = self.db.get_book_stats(self._book_data['id'], day_start)
        duration = self._book_data.get('duration')
        if not duration:
            book = self.db.get_book(self._book_path)
            if book:
                duration = book.duration

        speed = self.config.get_book_speed(self._book_id) or 1.0

        # Re-read progress from DB so Remaining reflects the latest saved position
        # even if the panel was opened before the most recent pause/book-switch write.
        fresh = self.db.get_book_dict(self._book_path)
        if fresh:
            self._book_data['progress'] = fresh.get('progress', 0.0)
        added_text = self._fmt_date_added(fresh.get('date_added') if fresh else None)
        furthest = stats['furthest_position']
        current  = self._book_data.get('progress') or 0.0
        if duration and duration > 0:
            pct = min(100, round((furthest / duration) * 100))
            self._furthest_bar.update_range(0, furthest, duration)
            self._furthest_pct_label.setText(f"{pct}%")
            remaining = max(0, duration - current)
            if speed != 1.0:
                self._stat_labels[0].setText(
                    f"{self._fmt(remaining / speed)} at {speed:g}x"
                )
            else:
                self._stat_labels[0].setText(self._fmt(remaining))
        else:
            self._furthest_bar.update_range(0, 0, 1)
            self._furthest_pct_label.setText("—")
            self._stat_labels[0].setText("—")

        self._stat_labels[1].setText(self._fmt(stats['total_seconds']))
        self._stat_labels[2].setText(str(stats['session_count']))

        sessions = self.db.get_book_sessions(self._book_data['id'])

        has_history = bool(sessions)
        self._session_list.setVisible(has_history)
        self._delete_history_btn.setVisible(has_history)

        if sessions:
            newest = sessions[0]
            try:
                ld = datetime.fromisoformat(newest['session_start'])
                secs = newest.get('listened_seconds') or 0.0
                self._stat_labels[3].setText(
                    f"{ld.strftime('%b')} {ld.day}  {ld.strftime('%H:%M')}  · {self._fmt(secs)}"
                )
            except Exception:
                self._stat_labels[3].setText("—")
        else:
            self._stat_labels[3].setText("—")

        if stats['first_session']:
            d = datetime.fromisoformat(stats['first_session'])
            self._stat_labels[4].setText(f"{d.strftime('%b')} {d.day}, {d.year}")
        else:
            self._stat_labels[4].setText("—")

        started_text = self._stat_labels[4].text()

        if stats['finished_count'] == 0:
            self._stat_labels[5].setText("—")
        elif stats['finished_count'] == 1:
            d = datetime.fromisoformat(stats['last_finished'])
            self._stat_labels[5].setText(f"{d.strftime('%b')} {d.day}, {d.year}")
        else:
            d = datetime.fromisoformat(stats['last_finished'])
            self._stat_labels[5].setText(
                f"{stats['finished_count']}× — last {d.strftime('%b')} {d.day}, {d.year}"
            )

        # Row visibility. Last session and Started need at least one session; Finished
        # needs a finish. A finished book merges Added and Started into one row; a finished
        # book with no sessions (manual finish) has no Started, so Added stays alone.
        has_sessions = stats['session_count'] > 0
        is_finished  = stats['finished_count'] > 0
        merge_added  = is_finished and has_sessions
        self._added_label.setText(added_text)
        self._added_started_label.setText(f"{added_text} · {started_text}")
        self._set_stat_row_visible(self._stat_keys[3], self._stat_labels[3], has_sessions)
        self._set_stat_row_visible(self._added_key, self._added_label, not merge_added)
        self._set_stat_row_visible(self._stat_keys[4], self._stat_labels[4],
                                   has_sessions and not is_finished)
        self._set_stat_row_visible(self._added_started_key, self._added_started_label,
                                   merge_added)
        self._set_stat_row_visible(self._stat_keys[5], self._stat_labels[5], is_finished)
        # Hiding/showing rows only QUEUES a layout pass. The slide-in grabs this panel
        # before the event loop runs it (PanelManager._start_book_detail_entry), so without
        # this the slide shows the previous book's row positions: spread out after a book
        # with more rows, overlapping after one with fewer.
        # The outer layout caches the grid widget's size hint; only the widget's own
        # updateGeometry() clears that cache. Then outer first, so the grid widget gets its
        # new height before the rows are placed in it.
        self._stats_grid_layout.invalidate()
        self._stats_grid_widget.updateGeometry()
        self._stats_outer_layout.activate()
        self._stats_grid_layout.activate()

        self._session_list.set_data(sessions[:4], duration or 0.0)
        self._update_finished_icon(stats['finished_count'] > 0)
        if rebuild_history:
            self._populate_history(sessions, duration or 0.0)
            self._apply_bar_colors()

    @staticmethod
    def _set_stat_row_visible(key_label, value_label, visible: bool) -> None:
        key_label.setVisible(visible)
        value_label.setVisible(visible)

    @staticmethod
    def _fmt_date_added(raw) -> str:
        """books.date_added is SQLite CURRENT_TIMESTAMP: UTC, no offset in the string.
        Started/Finished are local, so convert before formatting or a book added late in
        the evening shows the next day's date."""
        if not raw:
            return "—"
        try:
            d = datetime.fromisoformat(raw).replace(tzinfo=timezone.utc).astimezone()
        except (TypeError, ValueError):
            return "—"
        return f"{d.strftime('%b')} {d.day}, {d.year}"

    def _position_delete_history_confirm(self):
        btn = self._delete_history_btn
        tab = self._delete_history_tab_widget
        btn_pos = btn.mapTo(tab, btn.rect().topLeft())
        lbl = self._delete_history_confirm_label
        lbl.setGeometry(10, btn_pos.y() - 28 - 8, tab.width() - 20, 28)

    def _on_delete_book_stats(self):
        self._position_delete_history_confirm()
        self._delete_history_confirm_label.show()
        self._delete_history_confirm_label.raise_()
        self._delete_history_btn.setEnabled(False)
        self._delete_history_btn.setCursor(Qt.CursorShape.ArrowCursor)
        # setEnabled(False) drops Qt focus immediately if this button was just clicked (the
        # normal way to reach this method) — same reclaim as _clear_tag_input/_rebuild_tag_chips.
        self.setFocus(Qt.FocusReason.OtherFocusReason)
        if self._delete_history_cancel_timer:
            self._delete_history_cancel_timer.stop()
        self._delete_history_cancel_timer = QTimer(self)
        self._delete_history_cancel_timer.setSingleShot(True)
        self._delete_history_cancel_timer.timeout.connect(self._cancel_delete_history)
        self._delete_history_cancel_timer.start(7000)

    def _cancel_delete_history(self):
        self._delete_history_confirm_label.hide()
        self._delete_history_btn.setEnabled(True)
        self._delete_history_btn.setCursor(Qt.CursorShape.PointingHandCursor)

    def _on_delete_book_stats_confirmed(self):
        self._cancel_delete_history()
        if self._book_path:
            self.db.delete_book_stats(self._book_data['id'], self._book_path,
                                      self.config.get_day_start_hour())
            self._refresh_stats()
            self.history_deleted.emit()

    def _populate_history(self, sessions: list, duration: float):
        for row in self._history_rows:
            row.deleteLater()
        self._history_rows.clear()
        self._confirming_history_row = None
        # Full rebuild — the previously-selected row object no longer exists, so a flat
        # reset (not _clear_history_selection, which reads into _history_rows) is correct.
        self._history_selected_index = -1

        accent = QColor(self._theme.get('library_slider_fill', '#888888'))
        bg     = QColor(self._theme.get('library_slider_bg',   '#333333'))
        neg    = QColor(self._theme.get('text', '#888888'))
        neg.setAlphaF(0.45)

        for i, s in enumerate(sessions):
            row = _HistoryRow(s, duration, accent, bg, index=i,
                              negative_color=neg,
                              parent=self._history_container)
            row.set_colors(accent, bg, self._theme)
            row.confirm_requested.connect(
                lambda checked=False, r=row: self._on_history_confirm_requested(r)
            )
            row.delete_confirmed.connect(self._on_history_delete_confirmed)
            row.hover_entered.connect(
                lambda r=row: self._on_history_hover_entered(r)
            )
            self._history_layout.addWidget(row)
            self._history_rows.append(row)

        self._resize_history_container()

    def _resize_history_container(self):
        n = len(self._history_rows)
        h = n * _HistoryRow.ROW_H if n > 0 else 0
        self._history_container.setFixedHeight(max(h, 1))

    def _on_history_confirm_requested(self, row):
        if self._confirming_history_row is not None and self._confirming_history_row is not row:
            self._confirming_history_row.dismiss_confirmation()
        self._confirming_history_row = row

    def _on_history_hover_entered(self, row):
        """Real mouse hover always wins over a stale keyboard selection elsewhere — same
        most-recent-input-wins rule most list widgets use. Without this, arrow-navigating to
        row B then moving the mouse onto row A left BOTH rows showing a hover-X simultaneously
        (reported live, 2026-08-12), since set_keyboard_selected/enterEvent only ever affect
        the row they're called on, with no cross-row reconciliation. Confirming rows are
        untouched here — _on_history_confirm_requested already owns that exclusivity, and
        set_keyboard_selected itself refuses to downgrade a 'confirming' row back to 'hover'."""
        idx = self._history_selected_index
        if 0 <= idx < len(self._history_rows) and self._history_rows[idx] is not row:
            self._history_rows[idx].set_keyboard_selected(False)
            self._history_selected_index = -1

    def _on_history_delete_confirmed(self, session_id: int):
        row = self._confirming_history_row
        self._confirming_history_row = None
        if row is None:
            return
        self.db.delete_session(session_id, self.config.get_day_start_hour())
        deleted_at = self._history_rows.index(row)
        self._history_rows = [r for r in self._history_rows if r is not row]
        # Every row after the deleted one shifts up one slot, flipping its
        # alternating stripe — restripe only those, in place, instead of the
        # full destroy/rebuild _populate_history does (which flashed visibly
        # right after the collapse finished).
        for i, r in enumerate(self._history_rows[deleted_at:], start=deleted_at):
            r.restripe(i, self._theme)
        # Clamp keyboard selection: the deleted row (index deleted_at) no longer exists, and
        # every row after it shifted up one slot along with its stripe. If the deleted row
        # WAS the selection (the usual case — Del arms the selected row), drop selection to
        # -1 rather than silently landing on whatever row slides into that slot. If selection
        # was elsewhere, keep it pointing at the same row (shift index down by one only when
        # the deletion happened strictly before it).
        if self._history_selected_index == deleted_at:
            self._history_selected_index = -1
        elif self._history_selected_index > deleted_at:
            self._history_selected_index -= 1

        # setFixedHeight() in __init__ pins minimumHeight to ROW_H too, which
        # would otherwise floor this collapse animation partway instead of
        # letting it reach 0.
        row.setMinimumHeight(0)

        anim = QPropertyAnimation(row, b"maximumHeight", self)
        anim.setDuration(150)
        anim.setStartValue(row.height())
        anim.setEndValue(0)

        def _finish():
            row.deleteLater()
            # row's own trash button (_trash_btn) is a QToolButton that could hold real Qt
            # focus if the user mouse-clicked it before confirming via keyboard (Space/Enter)
            # — deleting it can drop focus to None the same way _rebuild_tag_chips'/
            # _clear_tag_input's widget deletion does. Reclaim unconditionally.
            self.setFocus(Qt.FocusReason.OtherFocusReason)
            self._resize_history_container()
            # Only the Stats-tab numbers need a re-query here — restriping
            # already happened above, in place, right when the row was
            # removed from the list. A full _populate_history rebuild would
            # destroy and recreate every surviving row widget, which was the
            # source of a visible "flash" right after the collapse finished.
            self._refresh_stats(rebuild_history=False)
            # Per-session delete must refresh the *other* surfaces too. db.delete_session
            # already invalidated the streak-grid cache cell in-transaction, but the
            # stats panel's StreakGrid (mounted underneath this overlay when opened from
            # a stats row) won't re-query on its own. history_deleted is already wired to
            # stats_panel.refresh_all + library_panel.refresh (the bulk "delete all
            # history" path uses it); reuse it here. Closes REVIEW_PASS7 finding #9.
            self.history_deleted.emit()

        anim.finished.connect(_finish)
        anim.start()

    def _apply_bar_colors(self):
        from PySide6.QtGui import QColor
        fill = QColor(self._theme.get('library_slider_fill', '#888888'))
        bg   = QColor(self._theme.get('library_slider_bg',   '#333333'))
        self._session_list.set_colors(fill, bg, self._theme)
        for row in self._history_rows:
            row.set_colors(fill, bg, self._theme)
        self._furthest_bar.set_colors(fill, bg)

    def _style_completer_popup(self):
        t = self._theme
        bg = t.get('bg_dropdown', '#2A3A4A')
        fg = t.get('text', '#FFFFFF')
        accent = t.get('accent', '#5A8A9F')
        accent_dark = t.get('accent_dark', '#3A6A7F')
        popup = self._tag_completer.popup()
        if popup is None:
            return
        popup.setStyleSheet(f"""
            QAbstractItemView {{
                background-color: {bg};
                color: {fg};
                border: 1px solid {accent};
                border-radius: 4px;
                outline: none;
                font-size: 13px;
                padding: 2px;
            }}
            QAbstractItemView::item {{
                min-height: 24px;
                padding: 2px 6px;
            }}
            QAbstractItemView::item:selected {{
                background-color: {accent};
                color: {fg};
            }}
            QAbstractItemView::item:hover:!selected {{
                background-color: {accent_dark};
            }}
            QScrollBar:vertical {{
                width: 6px;
                background: {bg};
                border: none;
                margin: 0px;
            }}
            QScrollBar::handle:vertical {{
                background: {accent};
                min-height: 16px;
                border-radius: 3px;
            }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
                height: 0px;
            }}
        """)

    def _update_remove_btn_icon(self, hover: bool = False) -> None:
        if hover:
            color = "#cc3333"
            opacity = 1.0
        else:
            color = self._theme.get("accent", "#888888")
            opacity = 0.70
        pixmap = load_themed_icon("trash.svg", color, 16, opacity)
        self._remove_btn.setIcon(QIcon(pixmap))
        self._remove_btn.setContentsMargins(8, 0, 0, 0)
        self._remove_btn.setIconSize(QSize(16, 16))
        


    def _on_remove_clicked(self) -> None:
        if self._confirming_remove:
            return
        self._confirming_remove = True
        self._confirm_remove_label.setVisible(True)
        self._dur_save_stack.setCurrentWidget(self._confirm_remove_label)
        self._remove_btn.setCursor(Qt.CursorShape.ArrowCursor)
        color = self._theme.get("accent", "#888888")
        pixmap = load_themed_icon("trash.svg", color, 16, 0.35)
        self._remove_btn.setIcon(QIcon(pixmap))
        if self._remove_cancel_timer:
            self._remove_cancel_timer.stop()
        self._remove_cancel_timer = QTimer(self)
        self._remove_cancel_timer.setSingleShot(True)
        self._remove_cancel_timer.timeout.connect(self._cancel_remove)
        self._remove_cancel_timer.start(7000)

    def _on_confirm_remove(self) -> None:
        self.db.set_book_excluded(self._book_path, True)
        self._cancel_remove()
        self.book_removed.emit()
        if self._context != 'library':
            self._refresh_archived_state()

    def _cancel_remove(self) -> None:
        self._confirming_remove = False
        self._confirm_remove_label.setVisible(False)
        self._dur_save_stack.setCurrentWidget(self._duration_label)
        # Unconditional setVisible(True) here (pre-2026-09-26) re-showed the label whenever
        # remove-confirm was dismissed, regardless of whether the CURRENT book actually has a
        # duration. setVisible(False) never clears text, so a book with a genuinely missing
        # duration (blank on load, via _update_duration_label) would still be holding the
        # PREVIOUS book's duration text underneath — and every close routes through here (see
        # _on_close_clicked, which calls this unconditionally, not just when a remove was
        # actually in progress), so the stale text reappeared on every close for such a book,
        # then correctly hid again on the next open. Root-caused live 2026-09-26 (Pryme: blank on
        # open, previous book's duration appears on close, blank again on reopen — see NOTES.md).
        # _update_duration_label is the one place that owns this decision correctly (hidden with
        # cursor reset when duration is falsy, else fresh text/cursor for the CURRENT book/speed)
        # — call it instead of re-deriving the same logic here.
        self._update_duration_label()
        self._remove_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        if self._remove_cancel_timer:
            self._remove_cancel_timer.stop()
            self._remove_cancel_timer = None
        self._update_remove_btn_icon()

    def _refresh_archived_state(self) -> None:
        _book_dict = self.db.get_book_dict(self._book_path)
        self._is_archived = (
            _book_dict is None or
            bool(_book_dict.get('is_deleted')) or
            bool(_book_dict.get('is_excluded')) or
            bool(_book_dict.get('is_missing'))
        )
        # Two independent reasons get two independent icons, never both for
        # the SAME reason: ghost = user-excluded specifically; gravestone =
        # gone from disk, which covers BOTH is_missing (scanner-detected,
        # file vanished while still tracked) and is_deleted (location
        # removed) — a book can show both icons together (e.g. excluded AND
        # missing), but is_missing alone no longer also lights the ghost.
        self._is_excluded = bool(_book_dict and _book_dict.get('is_excluded'))
        self._is_missing = bool(_book_dict and (
            _book_dict.get('is_missing') or _book_dict.get('is_deleted')
        ))
        self._remove_btn.setVisible(not self._is_archived)
        self._sync_play_overlay()
        self._ghost_label.setVisible(self._is_excluded)
        if self._is_excluded:
            pixmap = load_themed_icon("ghost.svg", self._theme.get("accent", "#888888"), 16, 0.7)
            self._ghost_label.setPixmap(pixmap)
        self._missing_label.setVisible(self._is_missing)
        if self._is_missing:
            pixmap = load_themed_icon("missing.svg", self._theme.get("accent", "#888888"), 16, 0.7)
            self._missing_label.setPixmap(pixmap)
        if any(self._locks.values()):
            self._set_meta_state(_MetaActionState.LOCKED)
        else:
            self._set_meta_state(_MetaActionState.HIDDEN)
        # Reload the cover from its source file rather than re-wrapping the
        # currently-displayed pixmap. `to_grayscale` is lossy: re-applying it to
        # an already-grayscaled pixmap is fine when archiving, but when
        # UN-archiving (e.g. a location re-add resurrects this book while the
        # panel is open) the displayed pixmap is already gray and the original
        # colour is gone — so re-wrapping it could never restore colour. Loading
        # from disk lets _apply_cover decide grayscale vs colour from the fresh
        # _is_archived state. Falls back to the existing pixmap if no cover file.
        cover_path = self.db.get_active_cover_path(self._book_path)
        if cover_path and os.path.exists(cover_path):
            fresh = QPixmap()
            fresh.load(cover_path)
            if not fresh.isNull():
                self._apply_cover(fresh)
                return
        cover_pixmap = self._cover_label.pixmap()
        if cover_pixmap and not cover_pixmap.isNull():
            self._apply_cover(QPixmap(cover_pixmap))

    def on_theme_changed(self, theme: dict):
        self._theme = theme
        disc = QColor(theme.get('bg_main', '#000000'))
        disc.setAlphaF(0.75)
        self._play_overlay.set_colors(disc, QColor(theme.get('text', '#ffffff')))
        self._apply_bar_colors()
        self._style_completer_popup()
        self._update_remove_btn_icon()
        self._set_meta_state(self._meta_state)
        self._update_finished_icon(self._is_finished)
        self._cover_panel.on_theme_changed(theme)
        self._rebuild_tag_display(self._tag_display_tags)
        self._apply_file_view()
        self._ctx_menu.apply_theme(theme)
        if self._ghost_label.isVisible():
            pixmap = load_themed_icon("ghost.svg", theme.get("accent", "#888888"), 16, 0.7)
            self._ghost_label.setPixmap(pixmap)
        if self._missing_label.isVisible():
            pixmap = load_themed_icon("missing.svg", theme.get("accent", "#888888"), 16, 0.7)
            self._missing_label.setPixmap(pixmap)

    @staticmethod
    def _fmt(seconds: float) -> str:
        h = int(seconds // 3600)
        m = int((seconds % 3600) // 60)
        if h > 0:
            return f"{h}h {m}m"
        return f"{m}m"


class _RecentHistoryWidget(QWidget):
    """Non-scrollable panel: header + up to 4 session rows pinned to the bottom of the tab."""

    _ROW_H = 18
    _ROW_SPACING = 6
    _MAX_ROWS = 4
    _HEADER_TO_ROW_GAP = 6  # px between header baseline and first row

    def __init__(self, header: QLabel, parent=None):
        super().__init__(parent)
        self._accent = QColor("#9B59B6")
        self._bg = QColor("#3A1A50")
        self._theme: dict = {}

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        outer.addWidget(header)
        outer.addSpacing(self._HEADER_TO_ROW_GAP)

        self._layout = QVBoxLayout()
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(self._ROW_SPACING)
        self._layout.addStretch()
        outer.addLayout(self._layout)

        rows_h = self._ROW_H * self._MAX_ROWS + self._ROW_SPACING * (self._MAX_ROWS - 1)
        header_h = header.sizeHint().height()
        self.setFixedHeight(header_h + self._HEADER_TO_ROW_GAP + rows_h)

    def set_colors(self, accent: QColor, bg: QColor, theme: dict | None = None):
        self._accent = accent
        self._bg = bg
        if theme is not None:
            self._theme = theme
        for i in range(self._layout.count() - 1):
            item = self._layout.itemAt(i)
            if item and item.widget():
                bar = item.widget().findChild(_RangeBar)
                if bar:
                    bar.set_colors(accent, bg)

    def set_data(self, sessions: list, duration: float):
        # hide() called SYNCHRONOUSLY, deleteLater() kept for actual destruction — found live
        # 2026-09-24, via PanelManager._wire_slide_paint_suppression's panel.grab() call in
        # _start_book_detail_entry: deleteLater() only SCHEDULES destruction for the next
        # event-loop tick, so a widget removed from the layout here (takeAt) is un-parented
        # from LAYOUT but still alive and still PAINTABLE at the exact moment load_book()
        # returns and the slide's synchronous grab fires — right after _refresh_stats() calls
        # this method. Reported by Pryme as the previous book's recent-history rows visibly
        # overlapping the new book's on open, and a bold double-paint flash when reopening
        # the SAME book (both symptoms of two generations of row widgets briefly coexisting
        # in the grabbed pixmap). hide() is immediate and synchronous — it stops the widget
        # from painting right now, without touching WHEN it actually gets destroyed, so this
        # doesn't need the "is it safe to delete this synchronously" analysis a full
        # deleteLater()-removal would (this app has no call site that reaches set_data() from
        # a signal originating from one of these row widgets, but hide() sidesteps that
        # question entirely rather than relying on it).
        while self._layout.count() > 1:
            item = self._layout.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()

        for s in sessions:
            row = self._make_row(s, duration)
            self._layout.insertWidget(self._layout.count() - 1, row)

    def _make_row(self, s: dict, duration: float) -> QWidget:
        from datetime import timedelta
        row = QWidget()
        hbox = QHBoxLayout(row)
        hbox.setContentsMargins(0, 2, 0, 0)
        hbox.setSpacing(4)

        try:
            dt_start = datetime.fromisoformat(s['session_start'])
            secs = s.get('listened_seconds') or 0.0
            dt_end = dt_start + timedelta(seconds=secs)
            ts_text = (
                f"{dt_start.strftime('%b')} {dt_start.day}"
                f" {dt_start.strftime('%H:%M')}–{dt_end.strftime('%H:%M')}"
            )
        except Exception:
            ts_text = s.get('session_start', '—')

        ts_label = QLabel(ts_text)
        ts_label.setObjectName("stats_session_label")
        ts_label.setFixedWidth(92)
        hbox.addWidget(ts_label)

        pos_start = s.get('position_start') or 0.0
        pos_end = s.get('position_end') or 0.0
        delta = 0.0

        if duration > 0:
            def fmt_pct(v):
                return f"{v:.0f}%" if round(v, 1) % 1 == 0 else f"{v:.1f}%"
            raw_delta = (pos_end - pos_start) / duration * 100
            delta = min(100.0, max(-100.0, raw_delta))
            delta_str = f"+{fmt_pct(delta)}" if delta >= 0 else fmt_pct(delta)
            delta_label = QLabel(delta_str)
            pct = min(100, round((pos_end / duration) * 100))
            pct_label = QLabel(fmt_pct(pct))
        else:
            delta_label = QLabel("")
            pct_label = QLabel("")

        delta_label.setObjectName(
            "stats_session_label_dim" if delta < 0 else "stats_value_label"
        )
        delta_label.setFixedWidth(39)
        delta_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        hbox.addWidget(delta_label)
        hbox.addSpacing(6)

        neg = QColor(self._theme.get('text', '#888888'))
        neg.setAlphaF(0.45)
        bar = _RangeBar(pos_start, pos_end, duration, self._accent, self._bg,
                        negative_color=neg)
        bar.setFixedHeight(6)
        hbox.addWidget(bar, stretch=1)

        pct_label.setObjectName("stats_value_label")
        pct_label.setFixedWidth(32)
        pct_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        hbox.addWidget(pct_label)

        return row


class _HistoryRow(QWidget):
    """Session row for the History tab with hover-reveal trash and slide-in delete confirmation."""

    confirm_requested = Signal()       # trash clicked — panel uses this to coordinate exclusivity
    delete_confirmed  = Signal(int)    # "Delete?" clicked — emits session id
    hover_entered     = Signal()       # real mouse enterEvent — panel clears stale keyboard selection

    _OVERLAY_W   = 156   # width of expanded "Delete?" overlay (covers bar + pct area)
    _TRASH_W     = 45   # width of stage-1 trash icon reveal (covers pct label)
    _ANIM_MS     = 250
    _CONFIRM_SEC = 7

    # Row height used by _populate_history for container sizing
    ROW_H = 27

    def __init__(self, session: dict, duration: float,
                 accent: QColor, bg: QColor, index: int,
                 negative_color: QColor | None = None, parent=None):
        super().__init__(parent)
        self._session_id = session.get('id')
        self._accent = accent
        self._bg = bg
        self._negative_color = negative_color
        self._state = 'idle'   # idle | hover | confirming
        self._confirm_timer = QTimer(self)
        self._confirm_timer.setSingleShot(True)
        self._confirm_timer.setInterval(self._CONFIRM_SEC * 1000)
        self._confirm_timer.timeout.connect(self.dismiss_confirmation)
        self._anim: QPropertyAnimation | None = None

        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setObjectName("history_row")
        self.setFixedHeight(self.ROW_H)
        self._apply_row_bg(index)

        # ── base content ────────────────────────────────────────────────
        from datetime import timedelta
        hbox = QHBoxLayout(self)
        hbox.setContentsMargins(10, 2, 10, 2)
        hbox.setSpacing(4)

        try:
            dt_start = datetime.fromisoformat(session['session_start'])
            secs = session.get('listened_seconds') or 0.0
            dt_end = dt_start + timedelta(seconds=secs)
            ts_text = (
                f"{dt_start.strftime('%b')} {dt_start.day}"
                f" {dt_start.strftime('%H:%M')}–{dt_end.strftime('%H:%M')}"
            )
        except Exception:
            ts_text = session.get('session_start', '—')

        ts_label = QLabel(ts_text)
        ts_label.setObjectName("stats_session_label")
        ts_label.setFixedWidth(92)
        hbox.addWidget(ts_label)

        pos_start = session.get('position_start') or 0.0
        pos_end   = session.get('position_end')   or 0.0
        delta     = 0.0

        if duration > 0:
            def fmt_pct(v):
                return f"{v:.0f}%" if round(v, 1) % 1 == 0 else f"{v:.1f}%"
            raw_delta  = (pos_end - pos_start) / duration * 100
            delta      = min(100.0, max(-100.0, raw_delta))
            delta_str  = f"+{fmt_pct(delta)}" if delta >= 0 else fmt_pct(delta)
            delta_label = QLabel(delta_str)
            pct         = min(100, round((pos_end / duration) * 100))
            pct_text    = fmt_pct(pct)
        else:
            delta_label = QLabel("")
            pct_text    = ""

        delta_label.setObjectName(
            "stats_session_label_dim" if delta < 0 else "stats_value_label"
        )
        delta_label.setFixedWidth(39)
        delta_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        hbox.addWidget(delta_label)
        hbox.addSpacing(6)

        self._bar = _RangeBar(pos_start, pos_end, duration, accent, bg,
                              negative_color=self._negative_color)
        self._bar.setFixedHeight(6)
        bar_container = _HistoryRowBarContainer(self._bar)
        hbox.addWidget(bar_container, stretch=1)

        self._pct_label = QLabel(pct_text)
        self._pct_label.setObjectName("stats_value_label")
        self._pct_label.setFixedWidth(32)
        self._pct_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        hbox.addWidget(self._pct_label)

        # ── trash overlay (child, absolutely positioned) ─────────────────
        self._overlay = QWidget(self)
        self._overlay.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._overlay.setFixedHeight(self.ROW_H)

        ov_layout = QHBoxLayout(self._overlay)
        ov_layout.setContentsMargins(4, 0, 4, 0)
        ov_layout.setSpacing(0)

        self._trash_btn = QToolButton(self._overlay)
        self._trash_btn.setObjectName("history_row_trash_btn")
        self._trash_btn.setFixedSize(self._TRASH_W - 8, self.ROW_H - 4)
        self._trash_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        # QToolButton's default focus policy lets a click steal real Qt focus away from
        # BookDetailPanel, which owns keyPressEvent for History's Up/Down row nav (see
        # keyPressEvent's docstring: "the panel holds real Qt focus while open"). Once
        # _trash_btn had focus, arrow keys never reached the panel at all and fell through
        # to native QScrollArea scrolling instead — reproducing the exact partial-row
        # clipping the ROW_H-aligned viewport fix was meant to close, just via unaligned
        # native scroll steps rather than the old default margin. Reported live, 2026-08-12,
        # right after arming a row's delete confirmation and then pressing arrow keys.
        self._trash_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._trash_btn.clicked.connect(self._on_trash_clicked)
        self._trash_icon_color = '#cccccc'
        self._set_trash_icon(self._trash_icon_color)

        ov_layout.addWidget(self._trash_btn)

        # Start overlay fully off-screen right
        self._overlay.setGeometry(self.width(), 0, self._TRASH_W, self.ROW_H)

        # ── confirm panel (separate child, slides in from left of trash btn)
        self._confirm_panel = QWidget(self)
        self._confirm_panel.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._confirm_panel.setFixedHeight(self.ROW_H)

        cp_layout = QHBoxLayout(self._confirm_panel)
        cp_layout.setContentsMargins(6, 0, 6, 0)
        cp_layout.setSpacing(0)

        self._confirm_label = _ClickableLabel("Delete this session?")
        self._confirm_label.setObjectName("history_row_confirm_label")
        self._confirm_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._confirm_label.setCursor(Qt.CursorShape.PointingHandCursor)
        self._confirm_label.clicked.connect(self._on_confirm_clicked)
        cp_layout.addWidget(self._confirm_label)

        # Start confirm panel hidden (zero width, just left of trash overlay)
        self._confirm_panel.setGeometry(self.width() - self._TRASH_W, 0, 0, self.ROW_H)
        self._confirm_anim: QPropertyAnimation | None = None

        self.setMouseTracking(True)

    def _apply_row_bg(self, index: int):
        # Alternating background — theme keys with library_row fallback
        # Actual theme colors set via set_colors(); this sets a placeholder
        self._row_index = index

    def restripe(self, index: int, theme: dict):
        """Re-apply just the alternating background after this row's position
        shifted (e.g. a row above it was deleted) — cheaper than set_colors,
        which also re-applies the trash icon / confirm label styling that
        never depends on row index."""
        self._row_index = index
        key = 'session_history_row_one' if index % 2 == 0 else 'session_history_row_two'
        fallback_key = 'library_row_one' if index % 2 == 0 else 'library_row_two'
        row_bg = theme.get(key) or theme.get(fallback_key) or theme.get('bg_main', 'transparent')
        self.setStyleSheet(f"QWidget#history_row {{ background-color: {row_bg}; }}")
        self._overlay.setStyleSheet(f"QWidget {{ background-color: {row_bg}; }}")
        self._confirm_panel.setStyleSheet(f"QWidget {{ background-color: {row_bg}; }}")

    def set_colors(self, accent: QColor, bg: QColor, theme: dict | None = None):
        self._accent = accent
        self._bg = bg
        self._bar.set_colors(accent, bg)
        if theme:
            key = 'session_history_row_one' if self._row_index % 2 == 0 else 'session_history_row_two'
            fallback_key = 'library_row_one' if self._row_index % 2 == 0 else 'library_row_two'
            row_bg = theme.get(key) or theme.get(fallback_key) or theme.get('bg_main', 'transparent')
            self.setStyleSheet(f"QWidget#history_row {{ background-color: {row_bg}; }}")
            trash_color = theme.get('accent_light', '#cccccc')
            confirm_color = theme.get('text', '#ffffff')
            self._overlay.setStyleSheet(f"QWidget {{ background-color: {row_bg}; }}")
            self._confirm_panel.setStyleSheet(f"QWidget {{ background-color: {row_bg}; }}")
            self._trash_btn.setStyleSheet(
                "QToolButton { background: transparent; border: none; }"
            )
            self._confirm_label.setStyleSheet(
                f"color: {confirm_color}; font-weight: bold; font-size: 12px;"
            )
            if trash_color != self._trash_icon_color:
                self._trash_icon_color = trash_color
                self._set_trash_icon(trash_color)

    def _set_trash_icon(self, color: str):
        icon_size = self.ROW_H - 10  # 16px at ROW_H=26
        pixmap = load_themed_icon("x.svg", color, icon_size)
        self._trash_btn.setIcon(QIcon(pixmap))
        self._trash_btn.setIconSize(QSize(icon_size, icon_size))

    def dismiss_confirmation(self):
        if self._state == 'confirming':
            self._confirm_timer.stop()
            self._state = 'idle'
            self._slide_confirm(0)
            self._slide_overlay(0)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        row_w = self.width()
        if self._state == 'idle':
            self._overlay.move(row_w, 0)
            self._confirm_panel.setGeometry(row_w - self._TRASH_W, 0, 0, self.ROW_H)
        elif self._state == 'hover':
            self._overlay.setGeometry(row_w - self._TRASH_W, 0, self._TRASH_W, self.ROW_H)
            self._confirm_panel.setGeometry(row_w - self._TRASH_W, 0, 0, self.ROW_H)

    def enterEvent(self, event):
        super().enterEvent(event)
        self.hover_entered.emit()
        if self._state == 'idle':
            self._state = 'hover'
            self._slide_overlay(self._TRASH_W)

    def leaveEvent(self, event):
        super().leaveEvent(event)
        if self._state == 'hover':
            self._state = 'idle'
            self._slide_overlay(0)

    def set_keyboard_selected(self, selected: bool):
        """Keyboard-driven equivalent of enterEvent/leaveEvent — reuses the exact same
        _state/_slide_overlay transition real mouse hover uses, so there is one visual
        implementation, not two. Guarded the same way enterEvent/leaveEvent guard each other:
        selecting is a no-op if the row is already 'hover' (real mouse hover already showing
        the same reveal) or 'confirming' (already armed — never regress that back to hover).
        Deselecting only acts if the row is 'hover' with nothing else keeping it there (a real
        mouse hover taking over is handled by enterEvent/leaveEvent themselves, independent of
        this call)."""
        if selected:
            if self._state == 'idle':
                self._state = 'hover'
                self._slide_overlay(self._TRASH_W)
        else:
            if self._state == 'hover' and not self.underMouse():
                self._state = 'idle'
                self._slide_overlay(0)

    def force_idle_from_hover(self):
        """Unconditionally drop 'hover' back to 'idle', ignoring underMouse().

        Distinct from set_keyboard_selected(False), whose underMouse() guard deliberately
        PRESERVES a real mouse hover — correct when keyboard is stepping AWAY from a row
        the mouse isn't on. It's wrong for the opposite case this exists for: keyboard
        navigation moving to a DIFFERENT row while this one is still physically under the
        mouse (an arrow-key press doesn't move the cursor, so underMouse() stays True the
        whole time). Keyboard taking over must win regardless, or the row the mouse
        happens to be resting on keeps showing its own X forever alongside the new
        keyboard selection. Never touches 'confirming' — same exclusion as
        set_keyboard_selected. Reported live, 2026-08-12."""
        if self._state == 'hover':
            self._state = 'idle'
            self._slide_overlay(0)

    def _on_trash_clicked(self):
        self._state = 'confirming'
        self._slide_confirm(self._OVERLAY_W - self._TRASH_W)
        self._confirm_timer.start()
        self.confirm_requested.emit()

    def _on_confirm_clicked(self):
        self._confirm_timer.stop()
        self._state = 'idle'
        if self._session_id is not None:
            self.delete_confirmed.emit(self._session_id)

    def _slide_confirm(self, target_w: int):
        """Slide the confirm panel leftward from the left edge of the trash overlay."""
        if self._confirm_anim and self._confirm_anim.state() == QPropertyAnimation.State.Running:
            self._confirm_anim.stop()
        row_w = self.width()
        start_geom = self._confirm_panel.geometry()
        # Right edge of confirm panel is always flush with left edge of trash overlay
        end_geom = QRect(row_w - self._TRASH_W - target_w, 0, target_w, self.ROW_H)
        sliding_in = target_w > start_geom.width()
        self._confirm_anim = QPropertyAnimation(self._confirm_panel, b"geometry", self)
        self._confirm_anim.setDuration(self._ANIM_MS)
        self._confirm_anim.setEasingCurve(
            QEasingCurve.Type.OutCubic if sliding_in else QEasingCurve.Type.InOutQuad
        )
        self._confirm_anim.setStartValue(start_geom)
        self._confirm_anim.setEndValue(end_geom)
        self._confirm_anim.start()

    def _slide_overlay(self, target_w: int):
        """Animate overlay width by sliding its left edge; right edge stays at row right."""
        if self._anim and self._anim.state() == QPropertyAnimation.State.Running:
            self._anim.stop()
        start_geom = self._overlay.geometry()
        row_w = self.width()
        end_geom = QRect(row_w - target_w, 0, target_w, self.ROW_H)
        sliding_in = target_w > start_geom.width()
        self._anim = QPropertyAnimation(self._overlay, b"geometry", self)
        self._anim.setDuration(self._ANIM_MS)
        self._anim.setEasingCurve(
            QEasingCurve.Type.OutCubic if sliding_in else QEasingCurve.Type.InOutQuad
        )
        self._anim.setStartValue(start_geom)
        self._anim.setEndValue(end_geom)
        self._anim.start()


class _HistoryScrollArea(QScrollArea):
    """QScrollArea for the History tab's row list, stepping the mouse wheel by
    a whole _HistoryRow.ROW_H per notch instead of Qt's default pixel step.

    A bare QScrollArea's wheel step has no relationship to ROW_H, so repeated
    wheel scrolling would drift the content out of alignment with row
    boundaries and reproduce the same partial-row clipping the viewport-height
    fix above (book_detail_panel.py's BookDetailPanel.__init__, the 3px
    layout.addSpacing push) already closed for the static case. A real
    subclass, not an instance-attribute wheelEvent patch: this codebase's own
    CLAUDE.md records that pattern failing here before (an earlier
    stats_panel.py row-snap wheel handler assigned directly to an instance's
    wheelEvent and silently never fired for events delivered to the outer
    widget — only viewport()-targeted events reached it). Subclassing avoids
    that failure mode entirely. Same idiom as FinishedScrollRow.wheelEvent
    (stats_panel.py, fixed 2026-08-12 for the identical class of bug on the
    Recently-finished carousel).
    """

    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        if delta == 0:
            return
        bar = self.verticalScrollBar()
        step = _HistoryRow.ROW_H
        bar.setValue(bar.value() + (-step if delta > 0 else step))

    def scroll_to_row(self, row):
        """Keyboard-nav equivalent of ensureWidgetVisible, but ROW_H-aligned.

        QScrollArea.ensureWidgetVisible defaults to a 50px margin around the
        target widget — unrelated to ROW_H (27), so it can land the scrollbar
        at any pixel value, drifting the whole row list out of alignment with
        the viewport exactly like the unfixed wheel step did (reported live,
        2026-08-12, arrow-navigating the History tab: compare the first row's
        y-position before/after a long Down-arrow run — it visibly shifted).
        This only works because the viewport height is now an exact multiple
        of ROW_H (the earlier 3px layout.addSpacing fix, BookDetailPanel
        __init__) — both branches below compute a bar value that is itself an
        exact multiple of ROW_H as a consequence, not by rounding.
        """
        bar = self.verticalScrollBar()
        h = _HistoryRow.ROW_H
        row_top = row.y()
        row_bottom = row_top + h
        viewport_h = self.viewport().height()
        if row_top < bar.value():
            bar.setValue(row_top)
        elif row_bottom > bar.value() + viewport_h:
            bar.setValue(row_bottom - viewport_h)
