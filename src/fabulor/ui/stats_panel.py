# THEME_ANIM_TODO: SessionListWidget, FinishedBookThumb, FinishedScrollRow, StatsPanel
import math
import os
import random
import re
from datetime import date
from datetime import datetime
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QTabWidget, QLabel,
    QGridLayout, QSpinBox, QScrollArea, QPushButton, QApplication,
    QListView, QStyledItemDelegate, QStyle, QStyleOptionSpinBox, QAbstractItemView,
)
from PySide6.QtCore import (
    Qt, QRect, QRectF, Signal, QSize, QPoint, QPointF, QEvent, QThreadPool, QTimer, Property,
    QPropertyAnimation, QEasingCurve, QAbstractListModel, QModelIndex, QObject, QRunnable, Slot,
)
from PySide6.QtGui import QPainter, QColor, QFont, QFontMetrics, QPixmap, QImage, QIcon, QPen, QPainterPath, QKeyEvent, QCursor, QPolygon
from PySide6.QtWidgets import QAbstractScrollArea
from .cover_loader import CoverLoaderWorker, to_grayscale
from .cover_memory import COVERS
from .library import _cover_cache
from .icon_utils import render_logo_placeholder_bordered as _render_svg_placeholder_bordered
from .icon_utils import load_currentcolor_icon
from . import scrollbar_jump
from . import app_tooltip

# Fixed neutral grey used for SVG placeholders on archived (deleted/excluded) books.
# to_grayscale() on a raster cover looks right; applying it to a themed SVG placeholder
# does not — the SVG is already a flat icon and the grey wash just looks odd. Instead,
# render the placeholder in a fixed monochrome colour so it reads as intentionally greyed.
_ARCHIVED_PLACEHOLDER_COLOR = "#888888"

# StatsRowListView's keyboard/mouse hover-coexistence poll — see the design note in
# StatsRowListView.__init__. Same values as app.py's _KBDNAV_CURSOR_POLL_MS/
# _KBDNAV_CURSOR_JITTER_PX (the traveling-focus-marker's own, proven modality mechanism)
# deliberately, not independently tuned — no reason for this list to disagree with the rest
# of the app about how much cursor drift counts as "the user moved the mouse."
_STATS_KBDNAV_HOVER_POLL_MS = 60
_STATS_KBDNAV_HOVER_JITTER_PX = 3


def _make_stats_snap(view):
    """Row-snap function factory for a StatsRowListView's scrollbar.

    Walks sizeHintForRow per row rather than assuming the fixed
    _STATS_ROW_HEIGHT constant, so it stays correct if row heights ever
    become variable (e.g. a future header/section row). StatsRowDelegate
    currently returns a fixed 52px for every row, so this also terminates
    correctly today. Safe to call sizeHintForRow here (unlike the Library
    view): StatsRowListView uses ScrollPerPixel, and every row is uniform
    ListMode, not IconMode — see the scrollbar-jump investigation notes.
    """
    def snap(v):
        model = view.model()
        if model is None:
            return v
        y = 0
        for row in range(model.rowCount()):
            h = view.sizeHintForRow(row)
            if h <= 0:
                continue
            if y + h > v:
                return y
            y += h
        return y
    return snap


class BarChartWidget(QWidget):
    
    date_clicked = Signal(str)
    def __init__(self, parent=None):
        super().__init__(parent)
        self._data = []  # list of {'date': str, 'seconds': float}
        self._accent_color = QColor("#9B59B6")
        self._bar_rects = []
        self._hovered_index: int = -1
        self.setMouseTracking(True)
        self.setFixedHeight(110)
        self.setMinimumWidth(200)
        

    def set_accent_color(self, color: QColor):
        self._accent_color = color
        self.update()

    def set_data(self, days: list[dict]):
        self._data = days
        self.update()

    def paintEvent(self, event):
        if not self._data:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._bar_rects: list[tuple[QRect, str]] = []  # (rect, date_str)

        w = self.width()
        h = self.height()
        label_h = 16
        y_label_h = 12
        chart_h = h - label_h - y_label_h
        n = len(self._data)
        bar_gap = 4
        bar_w = max(4, (w - bar_gap * (n + 1)) // n)
        max_seconds = max((d['seconds'] for d in self._data), default=1)
        if max_seconds == 0:
            max_seconds = 1

        accent = self._accent_color
        max_idx = max(range(n), key=lambda i: self._data[i]['seconds'])

        for i, day in enumerate(self._data):
            x = bar_gap + i * (bar_w + bar_gap)
            ratio = day['seconds'] / max_seconds
            bar_h = max(2, int(ratio * chart_h)) if day['seconds'] > 0 else 0
            bar_y = y_label_h + chart_h - bar_h

            color = QColor(self._accent_color)
            if i == max_idx and day['seconds'] > 0:
                color = color.lighter(130)
            if i == self._hovered_index:
                color = color.lighter(150)
            painter.fillRect(x, bar_y, bar_w, bar_h, color)
            self._bar_rects.append((QRect(x, bar_y, bar_w, bar_h), day['date']))

            day_date = date.fromisoformat(day['date'])
            label = day_date.strftime('%a')
            painter.setPen(self.palette().text().color())
            font = QFont()
            font.setPointSize(7)
            painter.setFont(font)
            painter.drawText(QRect(x, h - label_h, bar_w, label_h),
                             Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom,
                             label)

        painter.setPen(self.palette().text().color())
        font = QFont()
        font.setPointSize(7)
        painter.setFont(font)
        if max_seconds > 0:
            max_bar_x = bar_gap + max_idx * (bar_w + bar_gap)
            painter.drawText(QRect(max_bar_x - 20, 0, bar_w + 40, y_label_h),
                             Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
                             self._format_seconds(max_seconds))
        if self._hovered_index != -1 and self._hovered_index != max_idx:
            hov = self._data[self._hovered_index]
            if hov['seconds'] > 0:
                hov_x = bar_gap + self._hovered_index * (bar_w + bar_gap)
                ratio = hov['seconds'] / max_seconds
                hov_bar_h = max(2, int(ratio * chart_h))
                hov_bar_y = y_label_h + chart_h - hov_bar_h
                painter.drawText(QRect(hov_x - 20, hov_bar_y - y_label_h, bar_w + 40, y_label_h),
                                 Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
                                 self._format_seconds(hov['seconds']))

        painter.end()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            for rect, date_str in self._bar_rects:
                if rect.contains(event.pos()):
                    self.date_clicked.emit(date_str)
                    break
    def mouseMoveEvent(self, event):
        new_index = -1
        for i, (rect, _) in enumerate(self._bar_rects):
            if rect.contains(event.pos()):
                new_index = i
                break

        if new_index != self._hovered_index:
            self._hovered_index = new_index
            self.setCursor(Qt.PointingHandCursor if new_index != -1 else Qt.ArrowCursor)
            self.update()
    def leaveEvent(self, event):
        # A leave delivered while this widget is NOT visible is synthetic: the
        # transport-bar blur grab hides and re-shows the whole panel on every
        # tick to photograph what is behind it, and Qt fires leave/enter at the
        # unmoved cursor position as a result. Same mechanism as the ThemeItem
        # "heartbeat" (NOTES.md 2026-07-21) and the stiff tassel.
        #
        # Dropping it matters here because this widget's cursor and its hover
        # index are set together in mouseMoveEvent but torn down separately: a
        # synthetic leave cleared _hovered_index while leaving the cursor a hand,
        # and with the mouse stationary no further mouseMoveEvent ever arrived to
        # reconcile them — so the grab cycle flipped the cursor hand<->arrow
        # several times a second over a bar.
        #
        # isVisible() AT LEAVE TIME is the right discriminator here, and that was
        # verified rather than assumed — NOTES.md records the same check being
        # DISPROVEN for ThemeItem, but that was isVisible() at ENTER time (the
        # panel is re-shown by then, so it read True); the confirmed discriminator
        # there was likewise the preceding leave's visibility. Measured live for
        # this widget while hovering a bar: 51 leaves with vis=False at the grab's
        # ~80-200ms cadence, against 2 genuine leaves with vis=True, and
        # hovered_index/cursor stable and CORRECT throughout the synthetic ones.
        if not self.isVisible():
            return
        self._hovered_index = -1
        # Restore the cursor alongside the index. mouseMoveEvent owns both
        # together; leaving only the index cleared let the two disagree.
        self.unsetCursor()
        self.update()

    @staticmethod
    def _format_seconds(seconds: float) -> str:
        h = int(seconds // 3600)
        m = round((seconds % 3600) / 60)
        if m == 60:
            h += 1
            m = 0
        if h > 0:
            return f"{h}h {m}m"
        return f"{m}m"


class SessionListWidget(QScrollArea):
    """Scrollable list of individual listening sessions with a partial-range bar."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        self._accent = QColor("#9B59B6")
        self._bg = QColor("#3A1A50")
        self._container = QWidget()
        self._layout = QVBoxLayout(self._container)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(6)
        self._layout.addStretch()
        self.setWidget(self._container)
        self.setMinimumHeight(80)
        self.setMaximumHeight(240)

    def set_colors(self, accent: QColor, bg: QColor):
        self._accent = accent
        self._bg = bg
        for i in range(self._layout.count() - 1):
            item = self._layout.itemAt(i)
            if item and item.widget():
                bar = item.widget().findChild(_RangeBar)
                if bar:
                    bar.set_colors(accent, bg)

    def set_data(self, sessions: list[dict], duration: float):
        while self._layout.count() > 1:
            item = self._layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        for s in sessions:
            row = self._make_row(s, duration)
            self._layout.insertWidget(self._layout.count() - 1, row)

    def _make_row(self, s: dict, duration: float) -> QWidget:
        row = QWidget()
        hbox = QHBoxLayout(row)
        hbox.setContentsMargins(0, 2, 0, 2)
        hbox.setSpacing(4)

        try:
            from datetime import timedelta
            dt_start = datetime.fromisoformat(s['session_start'])
            secs = s.get('listened_seconds') or 0.0
            dt_end = dt_start + timedelta(seconds=secs)
            ts_text = (
                f"{dt_start.strftime('%b')} {dt_start.day}"
                f" {dt_start.strftime('%H:%M')}–{dt_end.strftime('%H:%M')}"
            )
        except Exception:
            ts_text = s.get('session_start', '—')
            secs = 0.0

        ts_label = QLabel(ts_text)
        ts_label.setObjectName("stats_session_label")
        ts_label.setFixedWidth(92)
        hbox.addWidget(ts_label)

        pos_start = s.get('position_start') or 0.0
        pos_end = s.get('position_end') or 0.0

        if duration > 0:
            def fmt_pct(v):
                return f"{v:.0f}%" if round(v, 1) % 1 == 0 else f"{v:.1f}%"
            raw_delta = (pos_end - pos_start) / duration * 100
            delta = min(100.0, max(-100.0, raw_delta))
            delta_str = f"+{fmt_pct(delta)}" if delta >= 0 else fmt_pct(delta)
            delta_label = QLabel(delta_str)
            pct = min(100, round((pos_end / duration) * 100))
            pct_label = QLabel(f"{fmt_pct(pct)}")
        else:
            delta_label = QLabel("")
            pct_label = QLabel("")

        delta_label.setObjectName("stats_value_label")
        delta_label.setFixedWidth(36)
        delta_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        hbox.addWidget(delta_label)
        hbox.addSpacing(6)

        bar = _RangeBar(pos_start, pos_end, duration, self._accent, self._bg)
        bar.setFixedHeight(6)
        hbox.addWidget(bar, stretch=1)

        pct_label.setObjectName("stats_value_label")
        pct_label.setFixedWidth(32)
        pct_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        hbox.addWidget(pct_label)

        return row


class _RangeBar(QWidget):
    """Flat bar showing which portion of a book was covered in a session."""

    def __init__(self, pos_start: float, pos_end: float, duration: float,
                 accent: QColor, bg: QColor, negative_color: QColor | None = None,
                 parent=None):
        super().__init__(parent)
        self._start = pos_start
        self._end = pos_end
        self._duration = duration
        self._accent = accent
        self._bg = bg
        self._negative_color = negative_color

    @Property(QColor)
    def accent_color(self):
        return self._accent_color

    @accent_color.setter
    def accent_color(self, color: QColor):
        self._accent_color = color
        self.update()

    @Property(QColor)
    def bg_color(self):
        return self._bg

    @bg_color.setter
    def bg_color(self, color: QColor):
        self._bg = color
        self.update()

    def update_range(self, pos_start: float, pos_end: float, duration: float):
        self._start = pos_start
        self._end = pos_end
        self._duration = duration
        self.update()

    def set_colors(self, accent: QColor, bg: QColor):
        self._accent = accent
        self._bg = bg
        self.update()

    def paintEvent(self, event):
        from PySide6.QtGui import QPen
        painter = QPainter(self)
        w, h = self.width(), self.height()

        painter.fillRect(0, 0, w, h, self._bg)

        if self._duration > 0:
            x1_float = (self._start / self._duration) * w
            x2_float = (self._end / self._duration) * w

            is_negative = self._end < self._start
            fill_color = (self._negative_color
                          if is_negative and self._negative_color is not None
                          else self._accent)

            # Draw from the lesser to the greater x, regardless of direction.
            left = min(x1_float, x2_float)
            right = min(max(x1_float, x2_float), float(w))
            fill_width_float = right - left

            if fill_width_float > 0 and fill_width_float < 1:
                fill_width = 1
            else:
                fill_width = int(fill_width_float)
            painter.fillRect(int(left), 0, fill_width, h, fill_color)

        outline = QColor(self._accent)
        outline.setAlpha(120)
        painter.setPen(QPen(outline, 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(0, 0, w - 1, h - 1)

        painter.end()


# Row intrinsic height: 48px cover + 2px top/bottom margin (the original
# BookDayRow's layout.setContentsMargins(4, 2, 21, 2), now the delegate's
# own margin constants — see StatsRowDelegate).
_STATS_ROW_HEIGHT = 52

# BookDayRow's title/author labels previously had only an elision CAP (max_px), not a fixed
# width -- so short text produced a narrower label, shrinking the row's total width below the
# viewport, while long text (elided right up to the cap) produced a wider label. Either way the
# row's total intrinsic width varied per row, and since the row widget isn't clipped to the
# viewport, the right-aligned clock_lbl/prog_lbl visibly shifted left/right between rows/refreshes
# even with no scrollbar-visibility change. Fixed by giving title_lbl/author_lbl a hard
# setFixedWidth equal to the elision budget, computed to exactly fill the row layout's
# fixed-width budget: margins(4+4) + cover(48) + spacing(6) + content_block, where
# content_block = title_lbl + spacing(6) + clock_lbl(50) == author_lbl + spacing(6) + prog_lbl(98).
# The row's right margin was previously 21px (a leftover gutter reservation for a
# conditionally-shown scrollbar); now that the scrollbar gutter lives in the QScrollArea itself
# (always-on, see _fixup_scroll_policy), the row's own right margin only needs to match the left.
_STATS_TITLE_WIDTH = 134
_STATS_AUTHOR_WIDTH = 86

# Floors for the right-hand clock/prog columns once they stop reserving their full
# fixed CLOCK_W(50)/PROG_W(98) budget unconditionally and instead size to the real
# text ("14m" vs "23h 59m", "0% · 0% | +0%" vs "12.3% · 45.6% | +33.3%") — see the
# 2026-09-18 fix in StatsRowDelegate.paint. A floor keeps very short strings (e.g.
# a book with no progress data at all, prog_text == "") from collapsing the column
# to near-zero width, which would visually crowd the title against the row edge.
_STATS_CLOCK_MIN_WIDTH = 30
_STATS_PROG_MIN_WIDTH = 40


def _fixup_scroll_policy(scroll):
    """Keep the vertical scrollbar's gutter reserved at a constant width at all
    times (policy stays ScrollBarAlwaysOn -- set once at construction, never
    toggled) so viewport width -- and therefore every row's right-aligned content
    -- never shifts between refreshes, regardless of row count or scrollbar
    visibility. Only the handle's visibility/usability changes: hidden via QSS
    (object property) when content doesn't overflow the viewport by a full row,
    so the dead-but-visible scrollbar from a few px of rounding overflow never
    renders, without changing layout width."""
    content = scroll.widget()
    if content is None:
        return
    overflow = content.sizeHint().height() - scroll.viewport().height()
    bar = scroll.verticalScrollBar()
    needs_bar = overflow >= _STATS_ROW_HEIGHT
    if bar.property("inert") == (not needs_bar):
        return
    bar.setProperty("inert", not needs_bar)
    bar.setEnabled(needs_bar)
    bar.style().unpolish(bar)
    bar.style().polish(bar)


class FinishedBookThumb(QWidget):
    clicked = Signal(dict)
    def __init__(self, row_data: dict, assets_dir: str, placeholder_color: str = "#888888", parent=None):
        super().__init__(parent)
        self._row_data = row_data
        self._assets_dir = assets_dir
        self._placeholder_color = placeholder_color
        self._has_real_cover = False
        self.setFixedSize(47, 47)
        self._is_archived = (row_data.get("is_deleted", 0) or
                            row_data.get("is_excluded", 0) or
                            row_data.get("is_missing", 0) or
                            row_data.get("book_path") is None)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        cover_label = QLabel()
        cover_label.setFixedSize(47, 47)
        cover_label.setScaledContents(False)
        cover_label.setAlignment(Qt.AlignCenter)
        book_path = row_data.get("book_path")
        cover_path = row_data.get("cover_path")

        self._cover_label = cover_label

        active_cover_path = row_data.get("active_cover_path")
        load_path = active_cover_path or cover_path
        book_id = row_data.get("book_id")
        self._book_id = book_id
        cached = COVERS.any_size(book_id)
        if cached:
            self._apply_cover(cached)
        else:
            pm = _render_svg_placeholder_bordered(_ARCHIVED_PLACEHOLDER_COLOR if self._is_archived else placeholder_color, 34, 47, 47, offset_y=1)  # FinishedBookThumb init
            cover_label.setPixmap(pm)
            if book_path and load_path and os.path.exists(load_path):
                worker = CoverLoaderWorker(
                    type('_FT', (), {'path': book_path, 'cover_path': cover_path, 'id': book_id})(),
                    active_cover_path=active_cover_path,
                )
                worker.signals.cover_loaded.connect(
                    self._on_cover_loaded, Qt.ConnectionType.QueuedConnection
                )
                QThreadPool.globalInstance().start(worker)

        layout.addWidget(cover_label)

    def _on_cover_loaded(self, book_id, image):
        if image.isNull():
            return
        pixmap = QPixmap.fromImage(image)
        _cover_cache[self._book_id] = pixmap
        self._apply_cover(pixmap)

    def _apply_cover(self, pixmap):
        self._has_real_cover = True
        if self._is_archived:
            pixmap = to_grayscale(pixmap)
        side = min(pixmap.width(), pixmap.height())
        x = (pixmap.width() - side) // 2
        y = (pixmap.height() - side) // 2
        cropped = pixmap.copy(x, y, side, side)
        scaled = cropped.scaled(
            47, 47,
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self._cover_label.setPixmap(scaled)

    def update_placeholder_color(self, color: str):
        if self._has_real_cover or self._is_archived:
            return
        self._placeholder_color = color
        pm = _render_svg_placeholder_bordered(color, 34, 47, 47, offset_y=1)
        self._cover_label.setPixmap(pm)

    def refresh_cover(self, cover_path: str):
        book_path = self._row_data.get("book_path")
        book_id = self._row_data.get("book_id")
        if not book_path or not book_id:
            return
        if book_id in _cover_cache:
            del _cover_cache[book_id]
        if cover_path and os.path.exists(cover_path):
            worker = CoverLoaderWorker(
                type('_FT', (), {'path': book_path, 'cover_path': cover_path, 'id': book_id})(),
                active_cover_path=cover_path,
            )
            worker.signals.cover_loaded.connect(
                self._on_cover_loaded, Qt.ConnectionType.QueuedConnection
            )
            QThreadPool.globalInstance().start(worker)
        else:
            pm = _render_svg_placeholder_bordered(_ARCHIVED_PLACEHOLDER_COLOR if self._is_archived else self._placeholder_color, 34, 47, 47, offset_y=1)  # FinishedBookThumb refresh_cover
            self._cover_label.setPixmap(pm)

    def mousePressEvent(self, event):
        # Either button opens the detail — see BookDayRow.mousePressEvent.
        if event.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton):
            self.clicked.emit(self._row_data)


class FinishedScrollRow(QWidget):
    """Horizontally scrollable row of FinishedBookThumb widgets with edge scroll indicators."""
    ARROW_W = 11  # width of each edge-scroll arrow sliver
    THUMB_STEP = 51  # FinishedBookThumb width (47) + _layout spacing (4) — one thumbnail's stride

    def __init__(self, assets_dir: str, parent=None):
        super().__init__(parent)
        self._assets_dir = assets_dir
        self.setFixedHeight(51)

        self._scroll = QScrollArea(self)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setWidgetResizable(True)
        self._scroll.setSizeAdjustPolicy(QAbstractScrollArea.SizeAdjustPolicy.AdjustIgnored)
        self._scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        # QScrollArea's Qt DEFAULT focus policy is StrongFocus, not NoFocus like a plain
        # QWidget — found 2026-09-09 as the second half of a live-reported regression (Stats'
        # OTHER QScrollArea, Overall's own stat-grid wrapper, had the identical gap — see that
        # one's own comment in _build_overall_tab for the full mechanism). This row appears on
        # Overall, Day, Week, and Month (the "Recently finished" carousel), so a click on it
        # anywhere silently stole real Qt focus off the tab bar on every one of those tabs,
        # breaking arrow-key tab cycling (_handle_stats_arrows only acts when the tab bar
        # itself holds focus) with no visible sign anything had changed. This carousel already
        # has its own dedicated navigation (the left/right arrow buttons); it was never meant
        # to be a keyboard Tab stop.
        self._scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        self._container = QWidget()
        self._layout = QHBoxLayout(self._container)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(4)
        self._layout.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self._scroll.setWidget(self._container)

        # Gradient fade instead of a flat rgba box — a hard-edged black
        # rectangle reads as a jagged silhouette against light thumbnails
        # (dark covers just happen to blend with it by coincidence). Each
        # side fades from opaque at the OUTER screen edge (x1/y1 = 0 for
        # left, x2/y2 = 1 for right) toward fully transparent at the inner
        # edge nearest the thumbnail content, so there's no hard boundary
        # anywhere — just a soft vignette the arrow glyph sits on top of.
        self._hovered = False
        self._scrolling = False
        self._overlay_rgb = (0, 0, 0)        # set_arrow_colors() overrides per theme
        self._overlay_text_rgb = (255, 255, 255)

        self._left_arrow = QPushButton("◀", self)
        self._left_arrow.setFixedSize(self.ARROW_W, 51)
        self._left_arrow.setCursor(Qt.CursorShape.PointingHandCursor)
        self._left_arrow.clicked.connect(lambda: self._scroll_by(-self.THUMB_STEP))
        self._left_arrow.hide()

        self._right_arrow = QPushButton("▶", self)
        self._right_arrow.setFixedSize(self.ARROW_W, 51)
        self._right_arrow.setCursor(Qt.CursorShape.PointingHandCursor)
        self._right_arrow.clicked.connect(lambda: self._scroll_by(self.THUMB_STEP))
        self._right_arrow.hide()

        self._apply_arrow_styles()

        bar = self._scroll.horizontalScrollBar()
        bar.valueChanged.connect(self._update_arrows)
        bar.valueChanged.connect(self._on_scroll_value_changed)
        bar.rangeChanged.connect(self._update_arrows)

        # The actual scroll itself is instant (bar.setValue has no
        # animation — see _scroll_by/wheelEvent), so there's no real
        # "in progress" window to key off. This timer fakes one: each
        # scroll bumps opacity to 100% and restarts a short decay window;
        # if no further scroll arrives before it fires, opacity drops back
        # to the row-hover baseline (90%) — same effect as a real
        # "currently scrolling" state without animating the scroll itself.
        self._scroll_active_timer = QTimer(self)
        self._scroll_active_timer.setSingleShot(True)
        self._scroll_active_timer.timeout.connect(self._on_scroll_settled)

        self._current_sig = []

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._scroll.setGeometry(0, 0, self.width(), self.height())
        self._left_arrow.move(0, 0)
        self._right_arrow.move(self.width() - self.ARROW_W, 0)

    def enterEvent(self, event):
        self._hovered = True
        self._update_arrows()

    def leaveEvent(self, event):
        self._hovered = False
        self._left_arrow.hide()
        self._right_arrow.hide()

    def _update_arrows(self, *_):
        if not self._hovered:
            return
        bar = self._scroll.horizontalScrollBar()
        self._left_arrow.setVisible(bar.value() > bar.minimum())
        self._right_arrow.setVisible(bar.value() < bar.maximum())

    def _on_scroll_value_changed(self, *_):
        self._scrolling = True
        self._apply_arrow_styles()
        self._scroll_active_timer.start(300)

    def _on_scroll_settled(self):
        self._scrolling = False
        self._apply_arrow_styles()

    def set_arrow_colors(self, overlay_rgb: tuple[int, int, int], text_rgb: tuple[int, int, int]):
        """Theme-driven overlay color for the scroll-edge arrows — a fixed
        black gradient looks like a dark smudge against a light theme
        background (bg_main/bg_deep), so StatsPanel.on_theme_changed derives
        a light-vs-dark overlay from theme luminance and pushes it here.
        Per-cover contrast (some individual covers are light even in a dark
        theme, or vice versa) is deliberately NOT handled — that would mean
        recoloring per-thumbnail, which reads as the overlay "shape-shifting"
        thumbnail to thumbnail; theme-level contrast is the agreed trade-off."""
        self._overlay_rgb = overlay_rgb
        self._overlay_text_rgb = text_rgb
        self._apply_arrow_styles()

    def _apply_arrow_styles(self):
        # Flat solid-color sliver — no gradient, no border-radius, no
        # border. The gradient/derived-luminance approach was tried and
        # dropped (live testing across themes: black, white, and
        # darkened-bg_main overlays all either looked smudgy, too harsh, or
        # too thin to read clearly).
        #
        # Background opacity, base vs. hover (text opacity is separate,
        # below): row hovered (sliver visible at all) = base_a; sliver
        # itself hovered = 255 (full), via the :hover rule. base_a was
        # originally going to also bump to a near-full value while
        # _scrolling (see _on_scroll_value_changed/_on_scroll_settled —
        # that decay-timer machinery is still here), but base_a's two
        # branches were flattened to the same 220 — scrolling no longer
        # visibly changes the base opacity, only sliver-hover does.
        r, g, b = self._overlay_rgb
        tr, tg, tb = self._overlay_text_rgb
        base_a = 220 if self._scrolling else 220
        text_base_a, text_hover_a = 140, 200

        common = (
            f"background: rgba({r},{g},{b},{base_a});"
            f"color: rgba({tr},{tg},{tb},{text_base_a});"
            "font-size: 8px; border: none; border-radius: 0px; padding: 0px; margin: 0px;"
        )
        hover_common = (
            f"background: rgba({r},{g},{b},255);"
            f"color: rgba({tr},{tg},{tb},{text_hover_a});"
        )

        self._left_arrow.setStyleSheet(
            f"QPushButton {{ {common} }}"
            f"QPushButton:hover {{ {hover_common} }}"
        )
        self._right_arrow.setStyleSheet(
            f"QPushButton {{ {common} }}"
            f"QPushButton:hover {{ {hover_common} }}"
        )

    def set_items(self, rows: list[dict], click_callback, placeholder_color: str = "#888888"):
        # Order-sensitive signature: book_id alone misses changes that don't
        # alter membership but do alter what's rendered (re-finish reordering,
        # cover swaps, resurrection/exclusion flipping is_deleted, is_excluded,
        # or is_missing — three independent soft-delete-ish flags, see
        # CLAUDE.md). Comparing the full tuple per row keeps the no-rebuild
        # fast path for the common truly-unchanged case while still catching
        # everything that matters — avoids the rebuild-driven cover
        # flash/stutter risk on panel open.
        incoming_sig = [
            (r.get("book_id"), r.get("event_time"),
             r.get("active_cover_path") or r.get("cover_path"),
             r.get("is_deleted"), r.get("is_excluded"), r.get("is_missing"))
            for r in rows
        ]
        if incoming_sig == self._current_sig:
            return
        self._current_sig = incoming_sig
        while self._layout.count() > 0:
            item = self._layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.setParent(None)
        for row in rows:
            thumb = FinishedBookThumb(row, self._assets_dir, placeholder_color)
            thumb.clicked.connect(click_callback)
            self._layout.addWidget(thumb)
        n = len(rows)
        min_w = n * 47 + max(n - 1, 0) * 4  # thumb width + spacing between thumbs
        self._container.setMinimumWidth(min_w)
        # Defer arrow update until layout has settled
        from PySide6.QtCore import QTimer
        QTimer.singleShot(0, self._update_arrows)

    def _scroll_by(self, delta: int):
        bar = self._scroll.horizontalScrollBar()
        bar.setValue(bar.value() + delta)

    def wheelEvent(self, event):
        # angleDelta().y() is an arbitrary pixel-ish amount (120 per notch on most
        # mice, smaller/variable on trackpads) with no relationship to THUMB_STEP —
        # applying it directly to the scrollbar value let repeated wheel scrolling
        # drift out of alignment with thumbnail boundaries, leaving one partially
        # clipped at the edge (reported 2026-08-12). One wheel step now always
        # moves exactly one THUMB_STEP, same unit _scroll_by's arrow buttons use,
        # so wheel and arrows can never disagree on where a "step" lands.
        delta = event.angleDelta().y()
        if delta == 0:
            return
        self._scroll_by(-self.THUMB_STEP if delta > 0 else self.THUMB_STEP)


# --- Grid transition style (A/B toggle, gutters unaffected) ---
# "wave" : original behaviour — diagonal Mexico-wave alpha stagger (per-cell
#          delay = horizontal lead + vertical zigzag), pure alpha fade.
# "rows" : curtain sweep — one row revealed/concealed at a time, straight
#          top->bottom on reveal, bottom->top on conceal (mirrors the gutter
#          cascade direction). No diagonal/zigzag component. Deliberately
#          underwhelming — kept as the "worst case" baseline option.
# "pop"  : same diagonal wave timing as "wave", but cells also scale up from
#          a center-anchored inset rect as they reveal (and shrink back on
#          conceal) instead of only fading alpha. Current default.
# Other candidates tried and rejected: "ripple" (radial from center — left
# the panel empty too long), "cols"/"cols_zig" (symmetric column curtain,
# with/without zigzag — too slow, and speeding up felt off). Wave's longer
# diagonal path is what makes it read as intricate; nothing else tried matched it.
GRID_TRANSITION_STYLE = "pop"


def _grid_cell_anim(progress: float, row: int, col: int, n_rows: int, n_cols: int,
                     style: str = GRID_TRANSITION_STYLE) -> tuple[float, float]:
    """Returns (alpha_frac, scale_frac) for a cell at (row, col), both in 0..1,
    given the current global reveal/conceal progress (0..1) and grid extents.
    alpha_frac drives fillRect alpha; scale_frac (1.0 unless the style scales)
    drives an inset shrink so the cell pops in/out instead of just fading."""
    row_div = max(1, n_rows - 1)
    col_div = max(1, n_cols - 1)

    if style == "rows":
        # Straight row-at-a-time sweep — no column component at all.
        delay = (row / row_div) * 0.85
        alpha = max(0.0, min(1.0, (progress - delay) * 15))
        return alpha, 1.0

    # "wave" and "pop" share the existing diagonal-zigzag timing.
    h_delay = (col / col_div) * 0.25
    eff_row = row if col % 2 == 0 else (n_rows - 1 - row)
    v_delay = (eff_row / row_div) * 0.65
    delay = h_delay + v_delay
    alpha = max(0.0, min(1.0, (progress - delay) * 15))

    if style == "pop":
        return alpha, alpha
    return alpha, 1.0


class _StatsHistoryLookupSignals(QObject):
    finished = Signal(list)  # list[(Book, active_cover_path_or_None)]


class _StatsHistoryLookupWorker(QRunnable):
    """Runs LibraryDB.get_all_stats_history_books() off the main thread.

    Exists so the Day-tab eager pre-warm (see StatsPanel._eager_warm_stats_history_covers)
    never pays this query's cost (measured live 2026-08-08: ~27ms cold / ~2ms warm on
    this DB's real 70-book history) synchronously — same off-thread-DB-access pattern
    SessionRecorder already uses for its daemon-thread writes (CLAUDE.md), applied here
    to a read. `LibraryDB._get_conn()` opens a fresh sqlite3.connect() per call (never a
    shared long-lived connection object), so calling it from a QRunnable's run() has no
    cross-thread connection-sharing hazard — confirmed by reading _get_conn() directly,
    not assumed."""

    def __init__(self, db):
        super().__init__()
        self.signals = _StatsHistoryLookupSignals()
        self.finished = self.signals.finished
        self._db = db

    @Slot()
    def run(self):
        try:
            results = self._db.get_all_stats_history_books()
        except Exception:
            results = []
        self.finished.emit(results)


# ── StatsRowModel / StatsRowDelegate ────────────────────────────────────────
# Lazy, delegate-painted replacement for the per-row BookDayRow widget
# construction. Originally Day-tab-only (proof of concept); Week and Month
# both adopted the same pair 2026-08-09, completing the migration across all
# three tabs. See review/Spec_260805_stats_lazy_delegate.md for the design
# rationale (written when this was still Day-only).

ROLE_ROW_DATA = Qt.UserRole + 0
ROLE_IS_FINISHED = Qt.UserRole + 1
ROLE_IS_ARCHIVED = Qt.UserRole + 2


class StatsRowModel(QAbstractListModel):
    """Flat list model over one period's book rows (Day/Week/Month-shaped dicts).

    Parameterized by nothing period-specific — the three DB calls
    (get_daily_book_breakdown / get_books_listened_in_period /
    get_finished_in_period) all return identically-shaped row dicts (confirmed
    against db.py), so one model class serves all three periods. Only Day
    actually uses this in this pass; Week/Month are unmigrated.

    A dumb data holder: does not own or duplicate _period_rows_signature or
    the *_built_sig cache — that stays exactly where it is in StatsPanel. The
    caller decides whether to call set_rows at all.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._rows: list[dict] = []

    def rowCount(self, parent=QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(self._rows)

    def data(self, index: QModelIndex, role: int = Qt.DisplayRole):
        if not index.isValid() or not (0 <= index.row() < len(self._rows)):
            return None
        row = self._rows[index.row()]
        if role == ROLE_ROW_DATA:
            return row
        if role == ROLE_IS_FINISHED:
            return bool(row.get("is_finished", 0))
        if role == ROLE_IS_ARCHIVED:
            # Mirrors BookDayRow.__init__'s _is_archived derivation exactly
            # (stats_panel.py, BookDayRow) — a book is archived if its path is
            # missing (location removed), explicitly excluded, or confirmed
            # missing from disk.
            return (row.get("book_path") is None or
                    bool(row.get("is_deleted", 0)) or
                    bool(row.get("is_excluded", 0)) or
                    bool(row.get("is_missing", 0)))
        if role == Qt.DisplayRole:
            return row.get("book_title", "Unknown")
        return None

    def set_rows(self, rows: list[dict]) -> None:
        """Entry point called by _refresh_daily in place of the old
        BookDayRow construction loop. `finished` (the Finished-strip rows)
        is NOT passed here — that list stays entirely on the existing
        FinishedScrollRow path, untouched by this migration."""
        self.beginResetModel()
        try:
            self._rows = list(rows)
        finally:
            self.endResetModel()

    def row_data_at(self, row: int) -> dict | None:
        if 0 <= row < len(self._rows):
            return self._rows[row]
        return None

    def index_for_book_id(self, book_id) -> QModelIndex:
        """Linear scan is fine at Stats' row counts (a handful to low tens of
        rows per period) — no need to optimize this."""
        for i, row in enumerate(self._rows):
            if row.get("book_id") == book_id:
                return self.index(i, 0)
        return QModelIndex()


class StatsRowDelegate(QStyledItemDelegate):
    """Hand-painted single-row layout replacing BookDayRow's nested
    QHBoxLayout/QVBoxLayout widget construction — the ~70% of per-row cost
    measurement attributed to generic Qt widget/layout construction rather
    than pixmap decode (see the design doc's Context section).

    NOT a BookDelegate subclass — BookDelegate hardcodes BookModel's role
    contract and Library-only view-mode paint dispatch/editorEvent logic that
    doesn't transfer to a single uniform Stats row (confirmed by reading
    BookDelegate directly, per the design doc's own conclusion).

    Layout constants mirror BookDayRow's exactly (stats_panel.py) so the
    Day tab is visually identical pre/post-migration: 48x48 cover, 4/2/4/2
    margins, 6px spacing, title+clock on row 0, author+progress on row 1.
    """

    ROW_HEIGHT = _STATS_ROW_HEIGHT  # 52 — cover(48) + top/bottom margin(2+2)
    COVER_SIZE = 48
    MARGIN_H = 4
    MARGIN_V = 2
    SPACING = 6
    CLOCK_W = 50
    PROG_W = 98

    def __init__(self, theme: dict, placeholder_color: str = "#888888", parent=None):
        super().__init__(parent)
        self._placeholder_color = placeholder_color
        self._hovered_row = -1
        self._apply_theme(theme)
        # book_id -> QPixmap placeholder cache, mirrors BookDayRow's per-instance
        # render (render_logo_placeholder_bordered is not internally cached).
        self._placeholder_pixmap_cache: dict = {}
        self._archived_placeholder_pixmap = None
        # book_id -> grayscale-converted QPixmap, for archived rows. Measured
        # live (Step 4 re-measurement): without this cache, to_grayscale()
        # (a QImage format conversion + a QPainter composite pass, see
        # cover_loader.py) ran on EVERY paint() for an archived row — one
        # book ("Heart of Darkness", is_missing=1) painted at ~10ms vs ~1.3-
        # 2.5ms for its non-archived neighbors, every single repaint.
        # BookDayRow never had this cost because _apply_cover converts ONCE
        # at cover-LOAD time and caches the result pixmap in the QLabel;
        # this cache restores that same one-time-conversion property for the
        # delegate. Invalidated per-book_id by _day_on_cover_loaded /
        # _day_refresh_cover_for_path (StatsPanel) whenever _cover_cache
        # itself is written for that book_id — never grows stale.
        self._grayscale_cache: dict = {}

    def _apply_theme(self, theme: dict) -> None:
        def qc(hex_str, alpha=255):
            h = hex_str.lstrip('#')
            r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
            return QColor(r, g, b, alpha)

        # QLabel { color: t['text'] } is the blanket rule every BookDayRow
        # label except stats_book_title_finished/stats_book_time_label_dim
        # inherits (get_stats_stylesheet, themes.py) — no per-objectName
        # override exists for stats_book_title/stats_book_author/
        # stats_time_label/stats_book_time_label. Confirmed by reading
        # get_stats_stylesheet directly rather than assuming a dedicated rule.
        self._color_text = qc(theme.get('text', '#ffffff'))
        self._color_finished = qc(theme.get('stats_finished_title',
            theme.get('accent_light', theme.get('accent_dark', '#BA7BBA'))))
        self._color_dim = qc(theme.get('text', '#ffffff'), int(255 * 0.70))
        # Hover fill: rgba(accent, 0.12) via the [hovered="true"] dynamic
        # property rule (themes.py) — NOT Qt's :hover pseudo-state (see
        # ScrollHoverTracker's docstring on why widget rows needed that
        # workaround; a real QListView doesn't).
        self._hover_color = qc(theme.get('accent', '#ffffff'), int(255 * 0.12))
        self._placeholder_pixmap_cache = {}
        self._archived_placeholder_pixmap = None

    def set_placeholder_color(self, color: str) -> None:
        if color == self._placeholder_color:
            return
        self._placeholder_color = color
        self._placeholder_pixmap_cache = {}

    def set_hovered_row(self, row: int) -> None:
        self._hovered_row = row

    # ── Sizing ───────────────────────────────────────────────────────────────

    def sizeHint(self, option, index):
        return QSize(option.rect.width() if option.rect.width() > 0 else 200, self.ROW_HEIGHT)

    # ── Cover sourcing ───────────────────────────────────────────────────────
    # Reuses _cover_cache (library.py module-level singleton) and
    # CoverLoaderWorker in raw mode exactly as BookDayRow does — no new
    # loading mechanism. Dispatch-on-miss lives on the view (needs access to
    # the model for the dataChanged emit); this method only reads the cache.

    def _cover_pixmap(self, book_id, is_archived: bool):
        pm = COVERS.any_size(book_id)
        if pm is None:
            return None
        if not is_archived:
            return pm
        cached_gray = self._grayscale_cache.get(book_id)
        if cached_gray is not None:
            return cached_gray
        gray = to_grayscale(pm)
        self._grayscale_cache[book_id] = gray
        return gray

    def invalidate_cover(self, book_id) -> None:
        """Drop any cached grayscale conversion for book_id — call whenever
        _cover_cache[book_id] itself is replaced, so a stale grayscale
        pixmap can never survive a real cover change."""
        self._grayscale_cache.pop(book_id, None)

    def _placeholder_pixmap(self, is_archived: bool):
        if is_archived:
            if self._archived_placeholder_pixmap is None:
                self._archived_placeholder_pixmap = _render_svg_placeholder_bordered(
                    _ARCHIVED_PLACEHOLDER_COLOR, 34, self.COVER_SIZE, self.COVER_SIZE, offset_y=1)
            return self._archived_placeholder_pixmap
        cached = self._placeholder_pixmap_cache.get(self._placeholder_color)
        if cached is None:
            cached = _render_svg_placeholder_bordered(
                self._placeholder_color, 34, self.COVER_SIZE, self.COVER_SIZE, offset_y=1)
            self._placeholder_pixmap_cache[self._placeholder_color] = cached
        return cached

    # ── Paint ────────────────────────────────────────────────────────────────

    def paint(self, painter: QPainter, option, index: QModelIndex):
        row = index.data(ROLE_ROW_DATA)
        if row is None:
            return
        is_finished = index.data(ROLE_IS_FINISHED)
        is_archived = index.data(ROLE_IS_ARCHIVED)

        painter.save()
        painter.setClipRect(option.rect)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        r = option.rect

        if index.row() == self._hovered_row:
            painter.fillRect(r, self._hover_color)

        # Cover thumbnail — vertically centered within the row (BookDayRow's
        # QHBoxLayout AlignVCenter default).
        #
        # Left offset is MARGIN_H + 1, NOT MARGIN_H, and this is a measured
        # fact, not a guess: live geometry probing of the real BookDayRow
        # (cover_label.geometry(), Week tab, `layout.setContentsMargins(4, 2,
        # 4, 2)`) reports the label at x=5, not x=4 — Qt adds 1px beyond the
        # configured left margin for this specific WA_StyledBackground +
        # QHBoxLayout combination (style().pixelMetric(PM_DefaultFrameWidth)
        # == 1 on this widget, consistent with the gap). Confirmed live
        # 2026-08-08 via a side-by-side screenshot pixel sample AND direct
        # widget-geometry introspection (both independently show the same
        # +1px): Day's cover previously sat 1px left of Week's.
        cover_x = r.x() + self.MARGIN_H + 1
        cover_y = r.y() + (r.height() - self.COVER_SIZE) // 2
        cover_rect = QRect(cover_x, cover_y, self.COVER_SIZE, self.COVER_SIZE)

        book_id = row.get("book_id")
        pm = self._cover_pixmap(book_id, is_archived)
        if pm is not None:
            scaled = pm.scaled(
                self.COVER_SIZE, self.COVER_SIZE,
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            # KeepAspectRatioByExpanding guarantees `scaled` is >= COVER_SIZE
            # in both dimensions with one dimension larger — a crop, not a
            # square result. BookDayRow's QLabel.setPixmap crops this for
            # free because the label's own fixed 48x48 bounds clip whatever
            # overflows. drawPixmap(QRect, QPixmap) has no such free clip —
            # it STRETCHES source to the destination rect, which squashes
            # the deliberately-oversized dimension back down instead of
            # cropping it. Draw at native (scaled) size, centered, and let
            # setClipRect do the cropping instead — mirrors what the QLabel
            # does implicitly. (Found live 2026-08-05: portrait covers were
            # rendering squashed-to-square in the Day-tab delegate.)
            draw_x = cover_rect.x() - (scaled.width() - cover_rect.width()) // 2
            draw_y = cover_rect.y() - (scaled.height() - cover_rect.height()) // 2
            # Archived-state signal is grayscale ONLY, no opacity dimming — a
            # deliberate decision (2026-08-09), not an oversight. BookDayRow
            # dims via a QGraphicsOpacityEffect on top of grayscale
            # (_apply_cover/setGraphicsEffect) — though that effect is a
            # separate, known bug (a bare QGraphicsOpacityEffect with no
            # parent/retained reference gets GC'd before it ever renders, so
            # BookDayRow/Week/Month's dimming has never actually applied — see
            # the CLAUDE.md rule on _dim_effect()). This delegate's own
            # painter.setOpacity() had no such bug and DID visibly dim; live
            # tuning (0.4 too faint, 0.8 "looks better than 1.0") found no
            # alpha value that could be adopted in isolation — any non-1.0
            # value would need matching changes to the Finished-period
            # carousels (FinishedBookThumb, all four periods) and the Tags
            # panel's archived-book thumbnails to stay visually consistent,
            # which was explicitly deferred, not done here. Grayscale alone
            # (_cover_pixmap) is a strong, unambiguous signal on its own and
            # needs no matching opacity change anywhere else.
            painter.save()
            painter.setClipRect(cover_rect)
            painter.drawPixmap(draw_x, draw_y, scaled)
            painter.restore()
        else:
            ph = self._placeholder_pixmap(is_archived)
            painter.drawPixmap(cover_rect, ph)

        # Content block starts after cover + spacing.
        #
        # Both offsets below are measured, not derived from SPACING/MARGIN_H
        # alone — live geometry probing of the real BookDayRow (Week tab, a
        # 252px-wide row) found content_block at x=60 (cover ends at x=53
        # exclusive, so the real cover-to-content gap is 7px, one more than
        # the configured SPACING=6) with its right edge (clock/prog labels'
        # right-aligned edge) at x=246 (row_width(252) - 6, one more than
        # MARGIN_H+1 would give, because r.right() below is Qt's INCLUSIVE
        # last-pixel convention — r.right() == 251 for this row, so
        # `251 - 60 - 5 == 186 == 246 - 60`). These are the exact real
        # numbers, applied directly rather than eyeballed from a screenshot.
        content_x = cover_rect.right() + 1 + self.SPACING + 1
        content_w = r.right() - content_x - (self.MARGIN_H + 1)
        content_h = r.height() - 2 * self.MARGIN_V
        content_y = r.y() + self.MARGIN_V

        title_font = QFont(option.font)
        title_font.setPointSize(max(1, title_font.pointSize() - 2))
        title_font.setBold(False)

        clock_font = QFont(title_font)

        # Row heights come from real font metrics, not a mechanical 50/50
        # split of content_h — the reference widget (BookDayRow) never fixes
        # a row height either: content_block is a QVBoxLayout(spacing=2) of
        # two QHBoxLayouts, each sized to its own QLabel sizeHint(), so the
        # two-line block's real height is line_h*2 + 2, which is shorter than
        # content_h and gets centered by the layout's AlignVCenter. Splitting
        # content_h in half instead (the original approach here) left dead
        # space inside each half, which is what read as "looser" than the
        # widget's row spacing. (Found live 2026-08-05, matched against a
        # side-by-side screenshot of Day vs. Week.)
        line_h = painter.fontMetrics().height()
        row_spacing = 2  # matches content_block.setSpacing(2) in BookDayRow
        block_h = line_h * 2 + row_spacing
        block_y = content_y + max(0, (content_h - block_h) // 2)

        # Row 0: title (left, elided) + clock time (right). CLOCK_W (50px) is sized
        # for the widest plausible clock string, but most real durations ("14m",
        # "1h 3m") need far less than that — the first version of this fix only
        # gave the title back slack from its OWN fixed cap and left CLOCK_W's
        # reservation untouched, which is why it produced no visible change (see
        # TODO_ARCHIVE.md — title_max was already <= the old fixed cap in a real
        # row, so nothing changed). The real waste is CLOCK_W itself: reserve only
        # what the actual clock text needs (never less than a floor so the column
        # doesn't jitter row to row), and let the title claim the rest.
        clock_seconds = row.get("clock_seconds") or 0.0
        clock_text = StatsPanel._format_duration(clock_seconds)
        clock_text_w = QFontMetrics(clock_font).horizontalAdvance(clock_text)
        clock_w = min(self.CLOCK_W, max(_STATS_CLOCK_MIN_WIDTH, clock_text_w + 2))
        title_max = max(0, content_w - self.SPACING - clock_w)
        title_text_w = QFontMetrics(title_font).horizontalAdvance(row.get("book_title", "Unknown"))
        title_w = min(title_max, max(_STATS_TITLE_WIDTH, title_text_w))
        row0_h = line_h
        # +1px live-measured nudge vs. Week/Month (2026-08-08 side-by-side
        # screenshot overlay) — the font-metrics-derived block_y above gets
        # the two-line block's overall centering right, but the title line
        # specifically still sits 1px high relative to the real BookDayRow;
        # not explained by any BookDayRow margin/spacing value found by
        # direct measurement, applied as a live-confirmed correction.
        title_row_y = block_y + 1
        title_rect = QRect(content_x, title_row_y, title_w, row0_h)
        clock_rect = QRect(content_x + content_w - clock_w, title_row_y, clock_w, row0_h)

        painter.setFont(title_font)
        painter.setPen(self._color_finished if is_finished else self._color_text)
        title_text = row.get("book_title", "Unknown")
        elided_title = painter.fontMetrics().elidedText(title_text, Qt.TextElideMode.ElideRight, title_rect.width())
        painter.drawText(title_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, elided_title)

        painter.setFont(clock_font)
        painter.setPen(self._color_text)
        painter.drawText(clock_rect, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, clock_text)

        # Row 1: author (left, elided) + progress delta (right). Same real-width-
        # with-a-floor approach as the title above — same fix shape as the clock
        # column: PROG_W (98px) is sized for the widest plausible "NN% · NN% |
        # +NN%" string, but reserve only what THIS row's actual prog text needs.
        author_font = QFont(title_font)

        duration = row.get("book_duration")
        pos_start = row.get("period_position_start")
        pos_end = row.get("period_position_end")
        prog_text = ""
        prog_is_negative = False
        if duration and duration > 0 and pos_start is not None and pos_end is not None:
            pct_start = min(100.0, pos_start / duration * 100)
            pct_end = min(100.0, pos_end / duration * 100)
            delta = pct_end - pct_start

            def fmt_pct(v):
                return f"{v:.0f}%" if round(v, 1) % 1 == 0 else f"{v:.1f}%"

            delta_str = f"+{fmt_pct(delta)}" if delta >= 0 else fmt_pct(delta)
            prog_text = f"{fmt_pct(pct_start)} · {fmt_pct(pct_end)} | {delta_str}"
            prog_is_negative = delta < 0

        prog_text_w = QFontMetrics(author_font).horizontalAdvance(prog_text)
        prog_w = min(self.PROG_W, max(_STATS_PROG_MIN_WIDTH, prog_text_w + 2)) if prog_text else _STATS_PROG_MIN_WIDTH
        author_max = max(0, content_w - self.SPACING - prog_w)
        author_text_w = QFontMetrics(author_font).horizontalAdvance(row.get("book_author", ""))
        author_w = min(author_max, max(_STATS_AUTHOR_WIDTH, author_text_w))
        # -2px live-measured nudge vs. Week/Month (2026-08-08, same overlay
        # check as the title nudge above) — not uniform with the title's
        # +1px, the two lines are not spaced symmetrically around block_y in
        # the real widget; applied as a live-confirmed correction, not
        # derived from a BookDayRow margin value.
        row1_y = block_y + row0_h + row_spacing - 2
        row1_h = line_h
        author_rect = QRect(content_x, row1_y, author_w, row1_h)
        prog_rect = QRect(content_x + content_w - prog_w, row1_y, prog_w, row1_h)

        painter.setFont(author_font)
        painter.setPen(self._color_text)
        author_text = row.get("book_author", "")
        elided_author = painter.fontMetrics().elidedText(author_text, Qt.TextElideMode.ElideRight, author_rect.width())
        painter.drawText(author_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, elided_author)

        if prog_text:
            painter.setFont(author_font)
            painter.setPen(self._color_dim if prog_is_negative else self._color_text)
            painter.drawText(prog_rect, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, prog_text)

        painter.restore()


class StatsRowListView(QListView):
    """QListView configured for StatsRowModel/StatsRowDelegate rows.

    Left- AND right-click both trigger `row_clicked` — mirrors BookDayRow's
    mousePressEvent exactly (both buttons open Book Detail; Stats has only
    one action per row, unlike Library where right-click is reserved for a
    context menu). Handled directly in mousePressEvent rather than through
    editorEvent/QListView.clicked (which by default only reacts to left-click
    selection) — this is the "right-click parity is not free" risk the design
    doc flags in §5, resolved the simplest way BookDayRow itself already
    resolves it.
    """
    row_clicked = Signal(dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setUniformItemSizes(True)
        self.setViewMode(QListView.ViewMode.ListMode)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        # ScrollPerItem (the QListView default) reports the scrollbar's
        # min/max/value in ITEM-COUNT units, not pixels — confirmed live: with
        # 9 rows and ~7 visible, verticalScrollBar().maximum() read 2 (rows of
        # overflow), not a pixel extent. Week/Month's real QScrollArea has no
        # such mode (QScrollArea is always pixel-based), and LibraryPanel's own
        # QListView (library.py, ~line 610) already sets ScrollPerPixel for
        # exactly this reason — mirrored here so wheel/keyboard scrolling
        # behaves the same way Week/Month's scrollbar does.
        self.setVerticalScrollMode(QListView.ScrollMode.ScrollPerPixel)
        self.setSelectionMode(QListView.SelectionMode.NoSelection)
        # Keyboard-navigable as of 2026-09-09 (was NoFocus, "BookDayRow was never focusable
        # either") — Day/Week/Month's row-list keyboard-nav pass. Up/Down move the SAME
        # `_hovered_row` mouse hover already uses (see keyPressEvent below), so "keyboard
        # cursor" and "mouse hover" are one shared concept, not two that could disagree —
        # explicit live design call: most-recent-input-wins with zero reconciliation code,
        # same principle as Tags' ScrollHoverTracker/Library's own hover mechanism.
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFrameShape(QListView.Shape.NoFrame)
        self.setEditTriggers(QListView.EditTrigger.NoEditTriggers)
        # BookDayRow sets the hand cursor on each ROW widget (stats_panel.py,
        # BookDayRow.__init__), not on the scroll container — the container
        # (QScrollArea, for Week/Month) keeps the default arrow cursor, so its
        # scrollbar shows an arrow too. Setting the cursor on the whole
        # QListView instead put a hand over EVERY child, including the
        # scrollbar (a child widget of the view) — confirmed live via
        # cursor().shape() on the scrollbar returning PointingHandCursor.
        # Scoping it to the viewport alone (the row-painting surface, the
        # closest equivalent to "a row widget" this delegate-based view has)
        # keeps the scrollbar's cursor at the style default.
        self.viewport().setCursor(Qt.CursorShape.PointingHandCursor)
        self.viewport().setMouseTracking(True)
        self.entered.connect(self._on_entered)
        # ── Keyboard/mouse hover coexistence ────────────────────────────────────────────
        # Two prior attempts on this exact list both failed live and are worth recording so
        # a THIRD ad hoc attempt doesn't get tried here again:
        #   1. Exact QCursor.pos() equality against a last-seen value, refreshed on every
        #      mouseMoveEvent. Reported live as not holding at all ("goes back to mouse...
        #      more aggressively") — this desktop's cursor-position reporting is not reliably
        #      exact-equal across two reads even with the physical mouse untouched (see
        #      CLAUDE.md's Wayland/KDE cursor-and-hover quirks), so exact equality was a
        #      near-always-true "moved" reading, close to no gate at all.
        #   2. A flat time-based suppression window after every keyboard move, ignoring ALL
        #      hover signals for ~150ms regardless of cursor position. Never actually
        #      verified live before this rewrite — abandoned because it was still built on
        #      the wrong primitive: reacting to `entered`, whose firing order relative to
        #      keyPressEvent's own scrollTo() is a Qt internal, not a contract this code can
        #      rely on.
        # This is a genuine third design, not a third patch on the same idea: it PORTS
        # MainWindow._kbdnav_cursor_poll (app.py) — the traveling-focus-marker's own
        # keyboard/mouse modality mechanism, proven across Settings/Speed/Sleep/Sprint — to
        # this row list. Same two ingredients, both load-bearing in the original:
        #   - A JITTER-TOLERANT anchor comparison (_KBDNAV_CURSOR_JITTER_PX equivalent
        #     below), not exact equality — attempt 1's actual bug, not the anchor concept.
        #   - A POLL, not an event-driven check. Qt's `entered` signal is what fires the
        #     synthetic re-evaluation in the first place (via keyPressEvent's scrollTo), so
        #     gating logic that itself runs FROM `entered` inherits the exact ambiguity it's
        #     trying to resolve — was this `entered` call real or a scrollTo echo? A poll
        #     never asks that question: it independently samples QCursor.pos() on its own
        #     clock, entirely decoupled from whatever triggered any specific `entered` call.
        # `_on_entered` (below) is now GATED, not authoritative, while keyboard mode is
        # active — mouse hover can only reclaim `_hovered_row` via the poll finding a
        # genuine, sustained mouse position over a REAL, DIFFERENT row (mirrors
        # _kbdnav_cursor_poll's _cursor_over_navigable_control check, not just raw movement).
        self._kbdnav_hover_active = False
        self._kbdnav_hover_anchor: QPoint | None = None
        self._kbdnav_hover_poll = QTimer(self)
        self._kbdnav_hover_poll.setInterval(_STATS_KBDNAV_HOVER_POLL_MS)
        self._kbdnav_hover_poll.timeout.connect(self._on_kbdnav_hover_poll)

    def _enter_kbdnav_hover_mode(self):
        """Call at the START of every keyboard-driven `_hovered_row` change (Up/Down/PgUp/
        PgDn/Home/End in keyPressEvent, and _enter_from_tab_bar). Arms the anchor at the
        cursor's CURRENT position — not wherever it was on some earlier keypress — so a
        cursor that has already drifted (but not far enough to reclaim) doesn't get a free
        pass on the next comparison. Idempotent: repeated keyboard presses just keep
        re-anchoring to "here, right now," which is exactly what should happen."""
        self._kbdnav_hover_active = True
        self._kbdnav_hover_anchor = QCursor.pos()
        if not self._kbdnav_hover_poll.isActive():
            self._kbdnav_hover_poll.start()

    def _exit_kbdnav_hover_mode(self):
        self._kbdnav_hover_active = False
        self._kbdnav_hover_anchor = None
        self._kbdnav_hover_poll.stop()

    def _on_kbdnav_hover_poll(self):
        """Hand hover back to the mouse only once it has both moved past jitter tolerance
        AND is genuinely resting over a real, different row — mirrors
        MainWindow._on_kbdnav_cursor_poll's own two-part test (jitter, then
        _cursor_over_navigable_control) so "moved a couple px across dead space" can't
        silently steal the highlight back mid-arrow-press."""
        anchor = self._kbdnav_hover_anchor
        if anchor is None:
            self._kbdnav_hover_poll.stop()
            return
        pos = QCursor.pos()
        if (abs(pos.x() - anchor.x()) < _STATS_KBDNAV_HOVER_JITTER_PX
                and abs(pos.y() - anchor.y()) < _STATS_KBDNAV_HOVER_JITTER_PX):
            return  # hasn't left its resting spot yet
        viewport_pos = self.viewport().mapFromGlobal(pos)
        if not self.viewport().rect().contains(viewport_pos):
            return  # moved, but off this list entirely — keyboard keeps the highlight
        index = self.indexAt(viewport_pos)
        if not index.isValid():
            return  # moved, but over dead space within the viewport — same reasoning
        self._exit_kbdnav_hover_mode()
        delegate = self.itemDelegate()
        if delegate is not None:
            prev = delegate._hovered_row
            delegate.set_hovered_row(index.row())
            if prev != index.row():
                self.viewport().update()

    def _on_entered(self, index: QModelIndex):
        # Real Qt signal — fires on both genuine mouse movement AND a scrollTo-triggered
        # synthetic re-evaluation, and there is no reliable way to tell those apart from
        # inside this handler (see the design note in __init__). While keyboard mode is
        # active, this is therefore SILENCED entirely; _on_kbdnav_hover_poll is the only
        # path that can hand hover back to the mouse. Once keyboard mode is off, this is
        # authoritative again, same as it always was.
        if self._kbdnav_hover_active:
            return
        delegate = self.itemDelegate()
        if delegate is not None:
            prev = delegate._hovered_row
            delegate.set_hovered_row(index.row())
            if prev != index.row():
                self.viewport().update()

    def mouseMoveEvent(self, event):
        # The viewport's PointingHandCursor (set in __init__, see that comment for why it's on
        # the viewport rather than the row widgets themselves) was UNCONDITIONAL — live-reported
        # 2026-09-08 as a regression, but confirmed on inspection to be pre-existing (916e125,
        # predates this session): `entered` only fires while hovering a VALID row, so it was
        # always correct as long as the viewport was never much taller than its real content.
        # This pass's row-list keyboard-nav didn't create that mismatch, but it's what made the
        # mismatch newly visible/reportable — a short list (few sessions that day) with the
        # "Finished this X" carousel hidden lets the list's stretch=1 layout allocation run well
        # past the last real row, and the hand cursor stayed pointing-hand over all of that dead
        # space with clicks silently doing nothing there. Qt's own `entered` signal has no
        # counterpart for "now hovering nothing" to hook the reverse transition onto, so this
        # explicit mouseMoveEvent override checks indexAt() directly and swaps to the plain
        # arrow cursor over empty space, restoring the hand only when back over a real row.
        # NOTE: cursor-shape sync deliberately bypasses keyboard-hover-mode entirely — that
        # mode only guards _hovered_row (the fill highlight) from a scrollTo's synthetic hover
        # echo; the cursor glyph itself has no such conflict and should always track whatever
        # is really under the pointer, keyboard mode or not.
        self._sync_cursor_to_index(self.indexAt(event.pos()))
        super().mouseMoveEvent(event)

    def _sync_cursor_to_index(self, index: QModelIndex):
        self.viewport().setCursor(
            Qt.CursorShape.PointingHandCursor if index.isValid() else Qt.CursorShape.ArrowCursor)

    def leaveEvent(self, event):
        # Must respect keyboard-hover mode exactly like showEvent/_on_entered do, for the same
        # reason: this fires on EVERY blur-grab hide tick (5-15x/sec while blur is enabled), not
        # only on a genuine mouse-leaves-the-widget event. Blanking _hovered_row here
        # unconditionally would erase the keyboard-selected row on every single tick while
        # keyboard mode is active, with showEvent (now correctly gated, see its own comment)
        # no longer there to restore it — the highlight would flicker to nothing or vanish
        # outright for as long as blur keeps grabbing. A REAL leave (the user's cursor actually
        # exiting the widget) is still handled correctly: it's exactly what
        # _on_kbdnav_hover_poll's own viewport().rect().contains() check is for — the poll will
        # notice the cursor left and clear keyboard mode on its own next tick.
        if not self._kbdnav_hover_active:
            delegate = self.itemDelegate()
            if delegate is not None and delegate._hovered_row != -1:
                delegate.set_hovered_row(-1)
                self.viewport().update()
        # NOT an unconditional PointingHandCursor reset (that was the original bug's twin: a
        # widget-visibility hide/show cycle — see showEvent's HOVER-TRACE comment below — fires
        # leaveEvent on every hide, and blindly restoring the hand here would repaint the wrong
        # cursor over dead space on every blur-grab cycle even after the mouseMoveEvent fix above.
        # Empty-space leaves should land on the arrow, same as everywhere else in dead space.
        self._sync_cursor_to_index(QModelIndex())
        super().leaveEvent(event)

    def showEvent(self, event):
        super().showEvent(event)
        # Re-derive hover from the CURRENT cursor position instead of waiting for
        # entered — the transport-bar blur (TransportBarBlurOverlay._grab_and_blur)
        # hides then shows this panel ~5-15x/sec while blur is enabled and any panel
        # is open (see transport_bar_blur.py). Hiding a widget correctly delivers a
        # real leaveEvent (Qt recomputes what's under the cursor), which clears the
        # hover fill; but re-showing only fires showEvent/enterEvent, NOT Qt's
        # entered signal — entered only fires on an actual mouse-move over a new
        # index, never on a visibility change alone. With a stationary cursor this
        # reads as "the highlight vanishes and never comes back until the mouse
        # moves"; with a slowly-moving cursor, each ~200ms hide/show cycle races
        # the movement and the highlight flickers on/off. Confirmed live
        # (2026-08-09) via HOVER-TRACE: a genuine leaveEvent(hovered_row_was=0)
        # fires at the hide, followed by showEvent/enterEvent with no _on_entered
        # in between. Fix: ask indexAt() directly what's under the cursor right
        # now, the same query a real mouse-move would trigger — restores the
        # correct hover immediately instead of leaving it stranded.
        #
        # MUST respect keyboard-hover mode exactly like _on_entered does (added
        # 2026-09-08, corrected same day): this handler fires on EVERY blur-grab
        # hide/show tick — 5-15x/sec, unconditionally, with zero relationship to real
        # user input — not just on a genuine app-level show. An earlier version of this
        # fix called _exit_kbdnav_hover_mode() here unconditionally, reasoning it was
        # "unrelated to keyboard state" — live-reported as the opposite of that:
        # "the problem is the blur. If I turn it off, I can navigate there with
        # arrows. If it is on, mouse always wins." With blur on, every one of those
        # 5-15 ticks/sec forcibly kicked keyboard nav back to wherever the mouse
        # physically rested, regardless of how recently or deliberately an arrow key
        # had just moved the highlight — the poll (_on_kbdnav_hover_poll) never got a
        # chance to be the sole authority it's designed to be, because this handler
        # was constantly overriding it via a completely unrelated trigger. Skipping
        # entirely while keyboard mode is active leaves the poll as the ONLY path
        # that can hand control back to real mouse movement, same as _on_entered.
        if self._kbdnav_hover_active:
            return
        pos = self.viewport().mapFromGlobal(QCursor.pos())
        if self.viewport().rect().contains(pos):
            index = self.indexAt(pos)
            self._sync_cursor_to_index(index)
            if index.isValid():
                delegate = self.itemDelegate()
                if delegate is not None:
                    prev = delegate._hovered_row
                    delegate.set_hovered_row(index.row())
                    if prev != index.row():
                        self.viewport().update()

    def mousePressEvent(self, event):
        if event.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton):
            index = self.indexAt(event.pos())
            if index.isValid():
                row_data = index.data(ROLE_ROW_DATA)
                if row_data is not None:
                    self.row_clicked.emit(row_data)
                    return
        super().mousePressEvent(event)

    def _owning_tab_bar(self):
        """The QTabBar of the nearest ancestor QTabWidget (Stats' own `tabs`) — walks the
        parent chain rather than hardcoding its depth, since this view sits several layout
        containers below it (StatsRowListView -> QWidget -> QStackedWidget -> QTabWidget).
        Used to exit the list back to the tab bar (Up at row 0, Home... no — see keyPressEvent
        for which keys use this) without this view needing a stored panel/tabs reference."""
        w = self.parentWidget()
        while w is not None and not isinstance(w, QTabWidget):
            w = w.parentWidget()
        return w.tabBar() if w is not None else None

    def keyPressEvent(self, event):
        key = event.key()
        model = self.model()
        row_count = model.rowCount() if model is not None else 0
        # Tab/Shift+Tab and Up-at-the-first-row all exit back to the tab bar — deliberately
        # NOT routed through the generic Tab-cycle (panel_tab_widgets excludes this view, see
        # that method's own comment) or Down's own boundary handling (which stays a no-op on
        # the LAST row — explicit live design call, no wrap). Live design call: "Up arrow or
        # Shift+Tab from the first row should go up to tab" — Tab (forward) goes there too,
        # for the same reason Down has nowhere further to go past this view: there is no
        # "next" widget after the row list in this tabbed layout worth landing on (a plain Tab
        # press before this fix landed on the main window's cover-art carousel instead, live-
        # reported as wrong).
        at_first_row = row_count == 0 or (self.itemDelegate() is not None
                                           and self.itemDelegate()._hovered_row <= 0)
        if (key in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab)
                or (key == Qt.Key.Key_Up and at_first_row)):
            tab_bar = self._owning_tab_bar()
            if tab_bar is not None:
                tab_bar.setFocus(Qt.FocusReason.TabFocusReason)
            event.accept()
            return
        if key in (Qt.Key.Key_Up, Qt.Key.Key_Down) and row_count:
            delegate = self.itemDelegate()
            current = delegate._hovered_row if delegate is not None else -1
            if current < 0:
                # Entering with no row highlighted at all (shouldn't normally happen — see
                # _enter_from_tab_bar, which always seeds row 0 before focus lands here — but
                # guard it the same way anyway): land on the first/last row rather than
                # stepping past the list's edge.
                new_row = 0 if key == Qt.Key.Key_Down else row_count - 1
            else:
                new_row = current + (1 if key == Qt.Key.Key_Down else -1)
            new_row = max(0, min(row_count - 1, new_row))
            self._enter_kbdnav_hover_mode()
            if delegate is not None and new_row != current:
                delegate.set_hovered_row(new_row)
                self.viewport().update()
            self.scrollTo(model.index(new_row, 0), QAbstractItemView.ScrollHint.EnsureVisible)
            event.accept()
            return
        if key in (Qt.Key.Key_PageUp, Qt.Key.Key_PageDown, Qt.Key.Key_Home,
                   Qt.Key.Key_End) and row_count:
            delegate = self.itemDelegate()
            current = delegate._hovered_row if delegate is not None else 0
            current = max(0, current)
            if key == Qt.Key.Key_Home:
                new_row = 0
            elif key == Qt.Key.Key_End:
                new_row = row_count - 1
            else:
                # A page is however many whole rows currently fit in the viewport — same
                # "visible extent" a real scrollbar page-step already uses, so PgUp/PgDn move
                # by the same amount a click in the scrollbar's track would scroll.
                row_h = max(1, self.sizeHintForRow(0))
                page = max(1, self.viewport().height() // row_h)
                new_row = current + (page if key == Qt.Key.Key_PageDown else -page)
            new_row = max(0, min(row_count - 1, new_row))
            self._enter_kbdnav_hover_mode()
            if delegate is not None and new_row != current:
                delegate.set_hovered_row(new_row)
                self.viewport().update()
            self.scrollTo(model.index(new_row, 0), QAbstractItemView.ScrollHint.EnsureVisible)
            event.accept()
            return
        # Enter/Space/Alt+Enter/Shift+Enter all open the highlighted row's book detail —
        # explicit live design call (2026-09-09), same single action every combination maps
        # to (mirrors mousePressEvent's own left-click-or-right-click-both-open-detail shape,
        # just for the keyboard). Deliberately does NOT special-case Alt/Shift as "different"
        # actions the way Library does (Alt+Enter there is specifically distinguished FROM a
        # bare Enter, which does something else) — Stats has only one action per row, so all
        # four keys converge on it.
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            delegate = self.itemDelegate()
            row = delegate._hovered_row if delegate is not None else -1
            if 0 <= row < row_count:
                row_data = model.index(row, 0).data(ROLE_ROW_DATA)
                if row_data is not None:
                    self.row_clicked.emit(row_data)
            event.accept()
            return
        # Left/Right must propagate up to StatsPanel.keyPressEvent, which already owns
        # period-cycling (_NAV_METHODS) for the current tab — NOT delegated to super(): a
        # direct synthetic-event test confirmed QAbstractItemView's own default keyPressEvent
        # silently CONSUMES Key_Left (presumably native horizontal-scroll/focus-chain handling,
        # even under NoSelection mode) rather than ignoring it, so routing through super() here
        # would swallow Left before it ever reached the parent. Explicitly ignore() instead —
        # confirmed via the same test that this correctly lets Qt's own propagation carry the
        # event up the parent chain unmodified, exactly like any other unhandled key on a plain
        # QWidget. Every OTHER key this method doesn't recognize (there are none expected in
        # practice, since the eventFilter this runs under only forwards keys _handle_stats_
        # arrows and this method between them already claim) also falls through to ignore()
        # rather than super(), for the same reason.
        event.ignore()

    def _enter_from_tab_bar(self) -> None:
        """Called when Down/Tab moves real keyboard focus from the tab bar onto this list
        (see MainWindow._handle_stats_arrows). Seeds `_hovered_row` to whatever the mouse is
        CURRENTLY resting on (matching mouse hover exactly, per the live design call — "down
        arrow goes to the first row, highlights using the current mouse hover"), or row 0 if
        the mouse isn't over any row (e.g. it's outside the panel, or resting on the header/
        scrollbar) — never leaves the list with nothing highlighted, since Up/Down would then
        have no current position to step from."""
        pos = self.viewport().mapFromGlobal(QCursor.pos())
        index = self.indexAt(pos) if self.viewport().rect().contains(pos) else QModelIndex()
        delegate = self.itemDelegate()
        model = self.model()
        if delegate is None or model is None:
            return
        row = index.row() if index.isValid() else (0 if model.rowCount() else -1)
        if row >= 0:
            # Entering keyboard-hover mode HERE, not just in keyPressEvent's Up/Down/etc.
            # branches, matters: the very first subsequent Up/Down press reads
            # delegate._hovered_row (set below) as `current` and calls _enter_kbdnav_hover_mode
            # again anyway, but between THIS seed and that first press, mouse movement should
            # already be treated as "the keyboard cursor was just placed here" rather than free
            # to silently reclaim before the user has pressed anything — i.e. the SAME cursor
            # position used to seed this row must be the anchor, not a stale one from whenever
            # keyboard mode last exited.
            self._enter_kbdnav_hover_mode()
            delegate.set_hovered_row(row)
            self.viewport().update()
            self.scrollTo(model.index(row, 0), QAbstractItemView.ScrollHint.EnsureVisible)

    def wheelEvent(self, event):
        # Every row is a fixed, uniform _STATS_ROW_HEIGHT (StatsRowDelegate.sizeHint), so the
        # scrollbar should always rest on a multiple of it — but a manually DRAGGED scrollbar
        # handle can land off that boundary, and native wheel scrolling (this method does not
        # otherwise override it — super() runs Qt's default per-notch amount, ~3 rows) only
        # ever applies a relative delta, so an off-pitch starting position persists through
        # every subsequent flick instead of self-correcting. Tags' own scrollbar
        # (tag_manager.py's _tag_rows_wheel) already had this snap-on-scroll behavior; Library
        # and Stats did not (reported live, 2026-08-12). Fix: let Qt's native wheel handling
        # run first (unchanged amount/direction — this does NOT replace the existing ~3-row
        # step with a different one), then round the RESULT to the nearest row boundary on the
        # next event-loop tick (QTimer.singleShot(0, ...) — same idiom used throughout
        # library.py for "after this paint/event cycle settles"; the corrected value isn't
        # available yet inside this call, since eventFilter/override callbacks run BEFORE
        # QAbstractItemView applies its own scroll).
        super().wheelEvent(event)
        bar = self.verticalScrollBar()
        h = _STATS_ROW_HEIGHT

        def _snap_after_native_scroll():
            v = bar.value()
            snapped = round(v / h) * h
            snapped = max(bar.minimum(), min(bar.maximum(), snapped))
            if snapped != v:
                bar.setValue(snapped)

        QTimer.singleShot(0, _snap_after_native_scroll)


class HourlyHeatmap(QWidget):
    """Heatmap: columns = days (newest left), rows = hours 0–23 top to bottom.
    Always shows N_DAYS columns including empty days.
    Hour labels (00:00, 03:00 …) on the left; date labels rotated -90° along the top.
    """

    N_DAYS = 14
    GAP = 1
    CELL = 14
    HOUR_LABEL_W = 32   # wide enough for "00:00" at 11pt
    DATE_LABEL_H = 44   # tall enough for rotated "May 05" at 11pt
    TOTAL_LABEL_H = 44  # bottom gutter for rotated total-minutes label

    def __init__(self, parent=None):
        super().__init__(parent)
        self._accent = QColor("#9B59B6")
        self._label_color = QColor("#9B59B6")
        self._dates: list[str] = []
        self._cells: dict = {}        # (date, hour) -> {seconds, books}
        self.setMouseTracking(True)
        self._hovered: tuple | None = None
        self._footer_alpha: float = 0.0
        self._footer_date: str | None = None  # column the fade is tracking
        self._reveal_progress: float = 1.0     # 1.0 = fully shown (default)
        self._label_progress: float = 1.0      # 1.0 = labels fully shown (at rest)
        self._label_sweep_in: bool = False

        from PySide6.QtCore import QPropertyAnimation, QEasingCurve
        # Animation for footer label
        self._fade_anim = QPropertyAnimation(self, b"footer_alpha")
        self._fade_anim.setDuration(180)
        self._fade_anim.setEasingCurve(QEasingCurve.Type.InOutQuad)

        # Animation for grid reveal wave
        self._reveal_anim = QPropertyAnimation(self, b"reveal_progress")
        self._reveal_anim.setDuration(1000)
        self._reveal_anim.setEasingCurve(QEasingCurve.Type.Linear)

        # Animation for the column-label sweep (Phase B transition)
        self._label_anim = QPropertyAnimation(self, b"label_progress")
        self._label_anim.setEasingCurve(QEasingCurve.Type.Linear)

        self._update_size()

    def _update_size(self):
        w = self.HOUR_LABEL_W + self.N_DAYS * (self.CELL + self.GAP)
        h = self.DATE_LABEL_H + 24 * (self.CELL + self.GAP) + self.TOTAL_LABEL_H
        self.setFixedSize(w, h)

    def get_footer_alpha(self) -> float:
        return self._footer_alpha

    def set_footer_alpha(self, v: float):
        self._footer_alpha = v
        self.update()

    def get_reveal_progress(self) -> float:
        return self._reveal_progress

    def set_reveal_progress(self, v: float):
        self._reveal_progress = v
        self.update()

    def animate_reveal(self):
        """Triggers the staggered 'Mexico wave' color animation."""
        self._reveal_anim.stop()
        self._reveal_anim.setStartValue(0.0)
        self._reveal_anim.setEndValue(1.0)
        self._reveal_anim.start()

    def animate_conceal(self, on_done=None):
        """Reverse wave (reveal_progress -> 0) draining the grid. Additive — does
        not alter animate_reveal or paintEvent. Restores the 1000ms reveal
        duration in the finished callback so a normal conceal->reveal sequence
        runs the reveal at full length."""
        self._reveal_anim.stop()
        prev = getattr(self, '_conceal_slot', None)
        if prev is not None:
            self._reveal_anim.finished.disconnect(prev)
            self._conceal_slot = None
        self._reveal_anim.setDuration(600)
        self._reveal_anim.setStartValue(self._reveal_progress)
        self._reveal_anim.setEndValue(0.0)
        if on_done is not None:
            def _f():
                self._reveal_anim.finished.disconnect(_f)
                self._conceal_slot = None
                self._reveal_anim.setDuration(1000)
                on_done()
            self._conceal_slot = _f
            self._reveal_anim.finished.connect(_f)
        self._reveal_anim.start()

    # --- column-label cascade (Phase B; mirror of StreakGrid's row-label cascade) ---
    # Each label fades in/out in place (no internal wipe); only the per-column
    # start-time stagger is animated. Cascade direction mirrors between the two
    # transitions: appearing (labels_in) starts at col 0 (newest, e.g. Jun 18) and
    # sweeps rightward (toward older columns); disappearing (labels_out) starts at
    # the oldest column and sweeps leftward back toward col 0 — the true mirror of
    # the appear direction, not the same sweep played in reverse.
    _LABEL_STAGGER_FRACTION = 0.5   # fraction of total duration spent staggering starts

    def get_label_progress(self) -> float:
        return self._label_progress

    def set_label_progress(self, v: float):
        self._label_progress = v
        self.update()

    def _label_local(self, cascade_pos: int, m: int) -> float:
        """Opacity fraction (0..1) for a label at the given cascade rank, given
        the current global _label_progress. Each label ramps over its own slice
        of the timeline, staggered evenly by rank; _label_progress rises 0->1
        for an entrance and falls 1->0 for an exit, and the per-label ramp
        tracks it directly (no inversion needed — the leading label simply
        owns the slice nearest progress's start value in either direction)."""
        per_col = self._LABEL_STAGGER_FRACTION / max(1, m - 1)
        start = cascade_pos * per_col
        span = 1.0 - self._LABEL_STAGGER_FRACTION
        if span <= 0:
            return 1.0 if self._label_progress >= start else 0.0
        if self._label_sweep_in:
            return max(0.0, min(1.0, (self._label_progress - start) / span))
        # Exit: progress falls 1->0. The leading label (cascade_pos=0) must
        # reach 0 first, so its window is the *last* slice of the 1->0 sweep
        # (i.e. anchored from the top), while the trailing label holds at 1.0
        # the longest (anchored from the bottom).
        end = 1.0 - start
        return max(0.0, min(1.0, (self._label_progress - (end - span)) / span))

    def _disconnect_label_slot(self):
        prev = getattr(self, '_label_slot', None)
        if prev is not None:
            self._label_anim.finished.disconnect(prev)
            self._label_slot = None

    def animate_labels_out(self, on_done=None):
        """Cascade the column labels out (1 -> 0). Oldest column leads, sweeping
        leftward toward col 0 — mirrors animate_labels_in's direction."""
        self._label_anim.stop()
        self._disconnect_label_slot()
        self._label_sweep_in = False
        self._label_anim.setDuration(600)
        self._label_anim.setStartValue(self._label_progress)
        self._label_anim.setEndValue(0.0)
        if on_done is not None:
            def _f():
                self._label_anim.finished.disconnect(_f)
                self._label_slot = None
                on_done()
            self._label_slot = _f
            self._label_anim.finished.connect(_f)
        self._label_anim.start()

    def animate_labels_in(self):
        """Cascade the column labels in (0 -> 1), riding alongside the reveal
        wave. Col 0 (newest) leads, sweeping rightward."""
        self._label_anim.stop()
        self._disconnect_label_slot()
        self._label_sweep_in = True
        self._label_anim.setDuration(1000)
        self._label_anim.setStartValue(0.0)
        self._label_anim.setEndValue(1.0)
        self._label_anim.start()

    from PySide6.QtCore import Property as _Property
    footer_alpha = _Property(float, get_footer_alpha, set_footer_alpha)
    reveal_progress = _Property(float, get_reveal_progress, set_reveal_progress)
    label_progress = _Property(float, get_label_progress, set_label_progress)

    @Property(QColor)
    def accent_color(self):
        return self._accent

    @accent_color.setter
    def accent_color(self, color: QColor):
        self._accent = color
        self.update()

    @Property(QColor)
    def label_color(self):
        return self._label_color

    @label_color.setter
    def label_color(self, color: QColor):
        self._label_color = color
        self.update()

    def set_accent_color(self, color: QColor):
        self._accent = color
        self._label_color = color
        self.update()

    def set_data(self, rows: list[dict], today: date):
        from datetime import timedelta
        self._dates = [
            (today - timedelta(days=i)).isoformat()
            for i in range(self.N_DAYS)
        ]
        self._cells = {(r['date'], r['hour']): r for r in rows}
        
        # Precompute per-column totals for responsive hit-testing and fade logic
        self._col_totals = {}
        for date_str in self._dates:
            self._col_totals[date_str] = sum(
                self._cells[(date_str, h)]['seconds']
                for h in range(24) if (date_str, h) in self._cells
            )
            
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)

        faint = QColor(self._accent)
        faint.setAlpha(30)
        faint_dim = QColor(self._accent)
        faint_dim.setAlpha(12)  # empty-day cells are dimmer still

        font = QFont()
        font.setPointSize(11)
        painter.setFont(font)

        grid_bottom = self.DATE_LABEL_H + 24 * (self.CELL + self.GAP)

        # Date labels — rotated -90°, dimmed for empty days
        # Cascade order: IN (sweep-in True) -> col 0 (newest) leads, sweeping right;
        #                OUT (sweep-in False) -> oldest column leads, sweeping left
        #                back toward col 0 — the true mirror of the IN direction.
        n_cols = self.N_DAYS
        sweep_in = self._label_sweep_in
        for col_i, date_str in enumerate(self._dates):
            cx = self.HOUR_LABEL_W + col_i * (self.CELL + self.GAP) + self.CELL // 2
            try:
                d = date.fromisoformat(date_str)
                label = d.strftime('%b %d')
            except ValueError:
                label = date_str
            has_data = self._col_totals.get(date_str, 0) > 0
            cascade_pos = col_i if sweep_in else (n_cols - 1 - col_i)
            local = self._label_local(cascade_pos, n_cols)
            if local <= 0.0:
                continue
            label_pen = QColor(self._label_color)
            base_alpha = 60 if not has_data else 255
            label_pen.setAlpha(round(base_alpha * local))
            painter.save()
            painter.setPen(label_pen)
            painter.translate(cx + 2, self.DATE_LABEL_H - 3)
            painter.rotate(-90)
            # After rotate(-90), rect height maps to horizontal ink space in widget coords.
            # CELL alone is too tight for glyphs with ink outside the em square (e.g. "J").
            # CELL * 2 with y=-CELL centers the rect and gives enough room for all glyphs.
            # The rect's y-axis maps to widget -x (leftward) after rotation, so shifting
            # it by -4 here moves the rendered label 4px left in widget space, off the
            # next cell column, without touching cx (cell anchor) or the hour labels.
            painter.drawText(
                QRect(2, -self.CELL - 4, self.DATE_LABEL_H, self.CELL * 2),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                label
            )
            painter.restore()

        # Hour labels on the left — every 3 hours as "00:00".
        # Cascade order mirrors StreakGrid's row-label cascade: IN -> top (00:00)
        # leads, cascading downward; OUT -> bottom leads, cascading upward.
        hours = list(range(0, 24, 3))
        n_hours = len(hours)
        for rank, hour in enumerate(hours):
            y = self.DATE_LABEL_H + hour * (self.CELL + self.GAP) + 1
            cascade_pos = rank if sweep_in else (n_hours - 1 - rank)
            local = self._label_local(cascade_pos, n_hours)
            if local <= 0.0:
                continue
            label_color = QColor(self._label_color)
            label_color.setAlpha(round(255 * local))
            painter.setPen(label_color)
            painter.drawText(
                QRect(0, y, self.HOUR_LABEL_W - 3, self.CELL),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                f"{hour:02d}:00"
            )

        # Cells
        for col_i, date_str in enumerate(self._dates):
            x = self.HOUR_LABEL_W + col_i * (self.CELL + self.GAP)
            has_data = self._col_totals.get(date_str, 0) > 0

            for hour in range(24):
                y = self.DATE_LABEL_H + hour * (self.CELL + self.GAP)

                anim_alpha, anim_scale = _grid_cell_anim(
                    self._reveal_progress, hour, col_i, 24, self.N_DAYS)

                c = self._cells.get((date_str, hour))
                if c:
                    intensity = min(1.0, c['seconds'] / 3600.0)
                    color = QColor(self._accent)
                    color.setAlpha(int((40 + intensity * 215) * anim_alpha))
                else:
                    color = QColor(faint if has_data else faint_dim)
                    base_a = 30 if has_data else 12
                    color.setAlpha(int(base_a * anim_alpha))

                if self._hovered == (date_str, hour) and c:
                    color = color.lighter(140)
                if anim_scale >= 1.0:
                    painter.fillRect(x, y, self.CELL, self.CELL, color)
                elif anim_scale > 0.0:
                    inset = (self.CELL * (1.0 - anim_scale)) / 2.0
                    painter.fillRect(QRectF(x + inset, y + inset,
                                             self.CELL - 2 * inset, self.CELL - 2 * inset), color)

        # Total-minutes footer — rotated -90°, below the grid, fades in/out on column hover
        if self._footer_date and self._footer_alpha > 0 and self._col_totals.get(self._footer_date, 0) > 0:
            col_i = self._dates.index(self._footer_date)
            total_min = round(self._col_totals[self._footer_date] / 60)
            label = f"{total_min}m"
            cx = self.HOUR_LABEL_W + col_i * (self.CELL + self.GAP) + self.CELL // 2
            footer_font = QFont()
            footer_font.setPointSize(13)
            painter.setFont(footer_font)
            pen_color = QColor(self._label_color)
            pen_color.setAlphaF(self._footer_alpha)
            painter.save()
            painter.setPen(pen_color)
            painter.translate(cx + 2, grid_bottom + self.TOTAL_LABEL_H)
            painter.rotate(-90)
            painter.drawText(
                QRect(0, -self.CELL // 2, self.TOTAL_LABEL_H - 2, self.CELL),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                label
            )
            painter.restore()

        painter.end()

    def _fade_to(self, target: float):
        self._fade_anim.stop()
        self._fade_anim.setStartValue(self._footer_alpha)
        self._fade_anim.setEndValue(target)
        self._fade_anim.start()

    def mouseMoveEvent(self, event):
        hit = self._hit_test(event.pos())
        if hit != self._hovered:
            self._hovered = hit
            self.update()
            new_date = hit[0] if hit else None
            # Only update the active footer date if the new target has listening data to show.
            # Otherwise, we just trigger a fade out of the current label.
            if new_date and self._col_totals.get(new_date, 0) > 0:
                if new_date != self._footer_date:
                    self._footer_date = new_date
                self._fade_to(1.0)
            else:
                self._fade_to(0.0)
        # Only show tooltip if hovering over a valid hour cell
        if hit and 0 <= hit[1] < 24 and hit in self._cells:
            c = self._cells[hit]
            try:
                d = date.fromisoformat(hit[0])
                friendly_date = f"{d.strftime('%b')} {d.day}"
            except ValueError:
                friendly_date = hit[0]
            total_min = max(1, round(c['seconds'] / 60)) if c['seconds'] > 0 else 0
            header = f"{friendly_date} {hit[1]:02d}:00 · {total_min} min"
            
            limit = 9
            sorted_books = sorted(c['books'], key=lambda x: -x['minutes'])
            display_books = sorted_books[:limit]
            truncated_count = len(sorted_books) - limit

            rows_html = "".join(
                f"<tr><td style='padding-right:15px'>{b['title']}</td>"
                f"<td align='right'>{b['minutes']}m</td></tr>"
                for b in display_books
            )
            more_color = f"rgba({self._label_color.red()}, {self._label_color.green()}, {self._label_color.blue()}, 0.5)"
            if truncated_count > 0:
                rows_html += f"<tr><td colspan='2' style='font-style: italic; color: {more_color}; padding-top: 2px;'>… and {truncated_count} more</td></tr>"

            # padding-right:1px on the rule's cell only: the tooltip's left
            # padding is 1px more than its right (3 vs 2, matching Qt's old
            # margin + indent; see QLabel#app_tooltip in themes.py), which left
            # the rule closer to the right border (2026-11-16). The text cells
            # don't get it: the last glyph's advance already leaves blank
            # space after the ink, and padding them too pushed "14 min"/"14m"
            # visibly left of centre.
            html = (
                f"<html><body style='font-size:12px'>"
                f"<table border='0' cellspacing='0' cellpadding='0'>"
                f"<tr><td colspan='2' align='center'><b>{header}</b></td></tr>"
                f"<tr><td colspan='2' style='padding-right:1px'><hr style='margin:3px 0'/></td></tr>"
                f"{rows_html}</table>"
                f"</body></html>"
            )

            # In-window tooltip (ui/app_tooltip.py): it places itself clear
            # of the cursor and inside the window, so no flip logic here.
            # Called on every mouse move; an unchanged tooltip stays put.
            app_tooltip.show_text(html, self, event.globalPosition().toPoint())
        else:
            app_tooltip.hide_text()

    def leaveEvent(self, event):
        self._hovered = None
        self._fade_to(0.0)
        self.update()

    def _hit_test(self, pos) -> tuple | None:
        x, y = pos.x(), pos.y()
        if x < self.HOUR_LABEL_W:
            return None
        col = (x - self.HOUR_LABEL_W) // (self.CELL + self.GAP)
        if 0 <= col < self.N_DAYS:
             row = (y - self.DATE_LABEL_H) // (self.CELL + self.GAP)
             return (self._dates[col], row)
        return None


class StreakGrid(QWidget):
    """364-day streak calendar. One cell per day: today is the top-left cell,
    days get older moving right then down (day_index = row*N_COLS + col).
    Listened days are filled with the accent color, unlistened days with a subdued
    shade of it; the longest consecutive run is a deep shade framed by an accent
    border; days a book was finished show a centered dot. Days before the first listening
    day are not "no listening" days — listening hadn't started — so they fade almost
    into the background instead. Colors: apply_theme.
    The left gutter holds the current-streak icon + number.

    Geometry mirrors HourlyHeatmap so the two can be swapped in place without
    reflowing the Timeline tab: same CELL, GAP, gutter width, and total 242x448.
    """

    N_ROWS = 26
    N_COLS = 14
    GAP = 1
    CELL = 14
    GUTTER_W = 32          # == HourlyHeatmap.HOUR_LABEL_W (cells start at same x)
    TOP_PAD = 44           # == HourlyHeatmap.DATE_LABEL_H (cells start at same y — grids align)
    BOTTOM_PAD = 14        # keep total 448: 44 + 26*(14+1) + 14 = 44 + 390 + 14 = 448

    # Cell colors come from six optional theme keys; each unset one is derived here.
    # Lightness targets are CIE L* (perceived lightness), not HSV value, which means
    # different brightness for different hues. Positions are fractions of the way
    # from bg_main's L* to the reference color's L*.
    _DEFAULT_BG = "#1A1A1A"       # bg_main fallback
    _EMPTY_POS = 0.35             # no_listening_cell: subdued mid-tone of accent
    _LONGEST_POS = 0.08           # longest_streak_cell: deep shade, framed by the outline
    _DOT_LIFT = 20.0              # regular_streak_dot: L* above its cell (median of the
    _DOT_SAT_SCALE = 0.5          #   hand-picked dots), at half its saturation,
    _DOT_L_MAX = 97.0             #   capped short of white;
    _DOT_MIN_LIFT = 8.0           #   if the cap leaves less lift than this, go darker

    def __init__(self, parent=None):
        super().__init__(parent)
        self._accent = QColor("#9B59B6")
        self._label_color = QColor("#9B59B6")
        self.apply_theme({"accent": self._accent.name(), "bg_main": self._DEFAULT_BG})
        self._cache: dict[str, int] = {}
        self._streak: dict = {}
        self._finished: set[str] = set()
        self._longest_dates: set[str] = set()
        self._history_start: str | None = None   # ISO date of the first listening day
        self._today: date | None = None
        self._reveal_progress: float = 1.0     # 1.0 = fully shown (default)
        self._label_progress: float = 1.0      # 1.0 = labels fully shown (at rest)
        self._label_sweep_in: bool = False
        self._streak_count: int = 0            # displayed count
        self._last_animated_streak: int | None = None  # value shown as of the last animate_streak_count()
        # Leg-2 grid tie-in: while a pause-then-tick is in flight, the newest
        # _pending_reveal_days day-cells (day_index 0..N-1) render as plain
        # "not yet listened" regardless of self._cache, until _revealed_days
        # catches up — driven in lockstep with the counter by the same timer
        # (see _run_streak_leg2). 0 pending = paint everything from _cache as
        # normal (the default, at-rest state).
        self._pending_reveal_days: int = 0
        self._revealed_days: int = 0

        self._reveal_anim = QPropertyAnimation(self, b"reveal_progress")
        self._reveal_anim.setDuration(1000)
        self._reveal_anim.setEasingCurve(QEasingCurve.Type.Linear)

        self._label_anim = QPropertyAnimation(self, b"label_progress")
        self._label_anim.setEasingCurve(QEasingCurve.Type.Linear)

        # Streak count-up: up to two legs, run sequentially. Leg 1: 0 ->
        # previously-shown value, always linear/even-paced, no slowdown (an
        # eased curve like OutCubic reads as an unwanted pause even when
        # nothing actually changed). Leg 2 (only when the streak increased):
        # previous -> current, short and snappy after an explicit pause —
        # reads as a distinct "tick over" rather than a continuation of leg 1.
        # Leg 2 is a discrete one-step-per-day timer (not a continuous tween)
        # so the number and the grid's per-cell reveal stay in lockstep; total
        # duration scales sub-linearly with day count (see _run_streak_leg2).
        self._STREAK_LEG1_MS = 800
        self._STREAK_PAUSE_MS = 550
        self._STREAK_LEG2_BASE_MS = 250
        self._STREAK_LEG2_SCALE_MS = 300
        self._STREAK_LEG2_CAP_MS = 1200
        self._STREAK_LEG2_SPEEDUP_AFTER_DAYS = 3   # 1-3 days keep the original pace
        self._STREAK_LEG2_SPEEDUP_FACTOR = 0.25     # time past the boundary runs at 25% (75% faster)
        self._streak_count_anim = QPropertyAnimation(self, b"streak_count")
        self._streak_count_anim.setEasingCurve(QEasingCurve.Type.Linear)
        self._streak_leg1_slot = None
        self._streak_leg2_timer: QTimer | None = None
        self._streak_leg2_step_timer: QTimer | None = None

        self._update_size()

    def get_streak_count(self) -> int:
        return self._streak_count

    def set_streak_count(self, v: int):
        self._streak_count = v
        self.update()

    streak_count = Property(int, get_streak_count, set_streak_count)

    def _update_size(self):
        w = self.GUTTER_W + self.N_COLS * (self.CELL + self.GAP)
        h = self.TOP_PAD + self.N_ROWS * (self.CELL + self.GAP) + self.BOTTOM_PAD
        self.setFixedSize(w, h)

    # --- reveal wave (same mechanism as HourlyHeatmap) ---
    def get_reveal_progress(self) -> float:
        return self._reveal_progress

    def set_reveal_progress(self, v: float):
        self._reveal_progress = v
        self.update()

    def animate_reveal(self):
        """Staggered construct wave — alternating columns, left-to-right."""
        self._reveal_anim.stop()
        self._reveal_anim.setDuration(1000)
        self._reveal_anim.setStartValue(0.0)
        self._reveal_anim.setEndValue(1.0)
        self._reveal_anim.start()

    def animate_conceal(self, on_done=None):
        """Reverse wave (reveal_progress -> 0) draining the grid. Restores the
        1000ms reveal duration before firing on_done so the next construct wave
        runs at full length."""
        self._reveal_anim.stop()
        prev = getattr(self, '_conceal_slot', None)
        if prev is not None:
            self._reveal_anim.finished.disconnect(prev)
            self._conceal_slot = None
        self._reveal_anim.setDuration(600)
        self._reveal_anim.setStartValue(self._reveal_progress)
        self._reveal_anim.setEndValue(0.0)
        if on_done is not None:
            def _f():
                self._reveal_anim.finished.disconnect(_f)
                self._conceal_slot = None
                self._reveal_anim.setDuration(1000)
                on_done()
            self._conceal_slot = _f
            self._reveal_anim.finished.connect(_f)
        self._reveal_anim.start()

    reveal_progress = Property(float, get_reveal_progress, set_reveal_progress)

    # --- label cascade (row date labels; mirror of HourlyHeatmap's column-label cascade) ---
    # Each label fades in/out in place (no internal wipe); only the per-row
    # start-time stagger is animated. Enter: top row leads, cascading downward.
    # Exit: bottom row leads, cascading upward (top row last) — the mirror image
    # of the enter direction, not the same sweep played in reverse.
    _LABEL_STAGGER_FRACTION = 0.5   # fraction of total duration spent staggering starts

    def get_label_progress(self) -> float:
        return self._label_progress

    def set_label_progress(self, v: float):
        self._label_progress = v
        self.update()

    label_progress = Property(float, get_label_progress, set_label_progress)

    def _label_local(self, cascade_pos: int, m: int) -> float:
        """Opacity fraction (0..1) for a label at the given cascade rank, given
        the current global _label_progress. Mirrors HourlyHeatmap._label_local —
        see its docstring for the enter/exit window placement rationale."""
        per_col = self._LABEL_STAGGER_FRACTION / max(1, m - 1)
        start = cascade_pos * per_col
        span = 1.0 - self._LABEL_STAGGER_FRACTION
        if span <= 0:
            return 1.0 if self._label_progress >= start else 0.0
        if self._label_sweep_in:
            return max(0.0, min(1.0, (self._label_progress - start) / span))
        end = 1.0 - start
        return max(0.0, min(1.0, (self._label_progress - (end - span)) / span))

    def _disconnect_label_slot(self):
        prev = getattr(self, '_label_slot', None)
        if prev is not None:
            self._label_anim.finished.disconnect(prev)
            self._label_slot = None

    def animate_labels_out(self, on_done=None):
        """Cascade the row labels out (1 -> 0). Bottom row leads, cascading upward."""
        self._label_anim.stop()
        self._disconnect_label_slot()
        self._label_sweep_in = False
        self._label_anim.setDuration(600)
        self._label_anim.setStartValue(self._label_progress)
        self._label_anim.setEndValue(0.0)
        if on_done is not None:
            def _f():
                self._label_anim.finished.disconnect(_f)
                self._label_slot = None
                on_done()
            self._label_slot = _f
            self._label_anim.finished.connect(_f)
        self._label_anim.start()

    def animate_labels_in(self):
        """Cascade the row labels in (0 -> 1), riding alongside the reveal wave.
        Top row leads, cascading downward."""
        self._label_anim.stop()
        self._disconnect_label_slot()
        self._label_sweep_in = True
        self._label_anim.setDuration(1000)
        self._label_anim.setStartValue(0.0)
        self._label_anim.setEndValue(1.0)
        self._label_anim.start()

    # --- color hooks (per-theme override pattern, mirrors HourlyHeatmap) ---
    @Property(QColor)
    def accent_color(self):
        return self._accent

    @accent_color.setter
    def accent_color(self, color: QColor):
        self._accent = color
        self.update()

    @Property(QColor)
    def label_color(self):
        return self._label_color

    @label_color.setter
    def label_color(self, color: QColor):
        self._label_color = color
        self.update()

    def set_accent_color(self, color: QColor):
        """Re-derive every unset color from a new accent (no theme dict to hand)."""
        self.apply_theme({"accent": color.name(), "bg_main": self._bg.name()})

    def apply_theme(self, theme: dict):
        """Cell colors from a resolved theme dict. Each of the six keys is optional;
        an unset one is derived (see the class constants). Labels and the streak
        count stay on accent."""
        def key(name, fallback):
            value = theme.get(name)
            return QColor(value) if value else fallback

        accent = QColor(theme.get("accent", "#9B59B6"))
        bg = QColor(theme.get("bg_main") or self._DEFAULT_BG)
        self._accent = accent
        self._label_color = QColor(accent)
        self._bg = bg
        self._regular_cell = key("regular_streak_cell", accent)
        self._empty = key("no_listening_cell", self._between(bg, accent, self._EMPTY_POS))
        self._longest_fill = key("longest_streak_cell",
                                 self._between(bg, self._regular_cell, self._LONGEST_POS))
        self._longest_outline = key("longest_streak_outline", accent)
        self._finished_dot = key("regular_streak_dot", self._light_dot(self._regular_cell))
        self._longest_dot = key("longest_streak_dot", self._finished_dot)
        self.update()

    @staticmethod
    def _lstar(color: QColor) -> float:
        from ..themes import _relative_luminance
        y = _relative_luminance(color.red(), color.green(), color.blue())
        return 116 * y ** (1 / 3) - 16 if y > 0.008856 else 903.3 * y

    @classmethod
    def _shade_at(cls, color: QColor, target_l: float) -> QColor:
        """color's hue and saturation, HSV value searched so L* lands on target_l."""
        h, s, _, a = color.getHsv()
        h = h if h >= 0 else 0
        lo, hi = 0.0, 255.0
        for _ in range(14):
            mid = (lo + hi) / 2
            if cls._lstar(QColor.fromHsv(h, s, int(mid))) < target_l:
                lo = mid
            else:
                hi = mid
        return QColor.fromHsv(h, s, int(round(lo)), a)

    @classmethod
    def _between(cls, bg: QColor, color: QColor, pos: float) -> QColor:
        bg_l = cls._lstar(bg)
        return cls._shade_at(color, bg_l + pos * (cls._lstar(color) - bg_l))

    @classmethod
    def _light_dot(cls, cell: QColor) -> QColor:
        # Always lighter than its cell: 51 of the 61 hand-picked dots are.
        # On a very bright cell (e.g. #00FF00) the lift can be out of reach at half
        # saturation even at full value; desaturate further until it isn't.
        # A cell already near white (Anomander's #FFFFFF) has no room above it, so
        # there the dot goes the same distance darker — a light grey, not black.
        h, s, v, _ = cell.getHsv()
        h = h if h >= 0 else 0
        cell_l = cls._lstar(cell)
        target = min(cls._DOT_L_MAX, cell_l + cls._DOT_LIFT)
        sat = int(s * cls._DOT_SAT_SCALE)
        if target - cell_l < cls._DOT_MIN_LIFT:
            return cls._shade_at(QColor.fromHsv(h, sat, v), cell_l - cls._DOT_LIFT)
        while True:
            dot = cls._shade_at(QColor.fromHsv(h, sat, v), target)
            if sat == 0 or cls._lstar(dot) >= target - 0.5:
                return dot
            sat //= 2

    # --- data ---
    def set_data(self, cache: dict, streak_info: dict,
                 finished_dates: set, today: date):
        """Store grid data and compute the longest run. Does NOT trigger
        animate_reveal(), animate_labels_in(), or animate_streak_count() —
        the caller owns all transition timing (mirrors the heatmap path), so
        a plain panel slide-reopen (refresh_current_tab -> _refresh_time ->
        set_data, no animate_* calls) shows everything statically at rest,
        exactly like the grid cells and labels already do."""
        self._cache = dict(cache)
        self._streak = dict(streak_info)
        self._finished = set(finished_dates)
        self._today = today
        self._longest_dates = self._compute_longest_run(self._cache)
        self._history_start = min((d for d, v in self._cache.items() if v == 1), default=None)
        if self._streak_count_anim.state() != QPropertyAnimation.State.Running:
            # Keep showing whatever was last animated to until a caller
            # explicitly asks for a new count-up (see animate_streak_count).
            self._streak_count = self._displayed_streak_target()
        self.update()

    def _displayed_streak_target(self) -> int:
        return int(self._streak.get('current', 0))

    def _disconnect_streak_leg1_slot(self):
        prev = self._streak_leg1_slot
        if prev is not None:
            try:
                self._streak_count_anim.finished.disconnect(prev)
            except (RuntimeError, TypeError):
                pass
            self._streak_leg1_slot = None

    def animate_streak_count(self, previous: int | None = None):
        """Count up to the current streak, in up to two legs:
        Leg 1 (always): 0 -> previous, linear, constant speed, no slowdown.
        Leg 2 (only if the streak increased since last shown): a short pause,
        then a quick snappy tick from previous -> current.
        If the streak hasn't changed since the last call, leg 1 alone runs
        0 -> current (skips leg 2 — there's nothing to tick over to).

        previous: the streak value as of the last time this animation
        actually ran. Defaults to self._last_animated_streak (this-session
        memory only); callers that need it to survive an app restart — i.e.
        StatsPanel, via config.get_last_shown_streak()/set_last_shown_streak()
        — must pass it explicitly. Without a persisted previous value, the
        very first animate_streak_count() call of a new session would always
        treat current as "unchanged" and skip the pause-then-tick leg even
        when the streak genuinely grew since the last time it was shown.

        Callers: _on_tab_changed (tab click) and the view-switch seam — never
        the bare set_data/refresh_current_tab path, so a panel slide-reopen
        never animates."""
        current = self._displayed_streak_target()
        if previous is None:
            previous = self._last_animated_streak
        if previous is None:
            previous = current   # first-ever reveal: no prior value to distinguish from

        self._streak_count_anim.stop()
        self._disconnect_streak_leg1_slot()
        if self._streak_leg2_timer is not None:
            self._streak_leg2_timer.stop()
            self._streak_leg2_timer = None
        if self._streak_leg2_step_timer is not None:
            self._streak_leg2_step_timer.stop()
            self._streak_leg2_step_timer = None

        grew = current > previous
        leg1_target = previous if grew else current
        self._streak_count_anim.setDuration(self._STREAK_LEG1_MS)
        self._streak_count_anim.setStartValue(0)
        self._streak_count_anim.setEndValue(leg1_target)

        # Grid tie-in: set BEFORE leg 1 starts (not at leg-2 start), so the
        # newest cells stay dimmed for the full duration of the count-up to
        # the OLD value and the pause — only popping in once leg 2 actually
        # ticks. Only the "full" path (this method) touches the grid;
        # catch_up_streak_count deliberately never does (slide-reopen must
        # never animate the grid).
        self._pending_reveal_days = (current - previous) if grew else 0
        self._revealed_days = 0
        self.update()

        if grew:
            def _on_leg1_finished():
                self._disconnect_streak_leg1_slot()
                timer = QTimer(self)
                timer.setSingleShot(True)
                timer.timeout.connect(lambda: self._run_streak_leg2(previous, current))
                timer.start(self._STREAK_PAUSE_MS)
                self._streak_leg2_timer = timer
            self._streak_leg1_slot = _on_leg1_finished
            self._streak_count_anim.finished.connect(_on_leg1_finished)

        self._last_animated_streak = current
        self._streak_count_anim.start()

    def catch_up_streak_count(self, previous: int | None):
        """Panel slide-reopen catch-up: the panel was already open on the
        Timeline tab in a prior session/switch (so QTabWidget.currentChanged
        never fires — _on_tab_changed is the only place that normally calls
        animate_streak_count, and the slide-reopen path deliberately never
        triggers grid LABEL animation). If the persisted previous value
        differs from the freshly-loaded current, that increment would
        otherwise go uncalled-out: set_data already snapped the display
        straight to current with no comparison. This shows previous
        immediately (no count-up, no grid touch), then after the same pause
        used elsewhere, ticks up to current with the leg-2 snap. A no-op
        (straight snap to current) if previous is None/unchanged/decreased —
        there's nothing to tick over to.

        Grid CELL reveal mirrors animate_streak_count's tie-in (see the
        comment there) when growing — set_data() is called by the caller
        (_refresh_time) BEFORE this method runs, and it paints new cells from
        self._cache immediately with no suppression of its own; without
        arming _pending_reveal_days here, any cell that already flipped to
        listened=1 in the DB (e.g. today's cell right after the day-boundary
        rollover rebuilt streak_grid_cache — see the rollover-timer rule in
        CLAUDE.md) renders lit up front, before the pause/tick even starts,
        instead of popping in with the count. This was unreachable before the
        rollover timer existed: streak_grid_cache could never contain a cell
        newer than what the last app-startup rebuild had computed, so a
        catch-up's newest cell was structurally always still unlit at this
        point. The rollover timer fixed the staleness and exposed this gap.
        Found live 2026-08-18 — see NOTES.md."""
        current = self._displayed_streak_target()
        self._streak_count_anim.stop()
        self._disconnect_streak_leg1_slot()
        if self._streak_leg2_timer is not None:
            self._streak_leg2_timer.stop()
            self._streak_leg2_timer = None
        if self._streak_leg2_step_timer is not None:
            self._streak_leg2_step_timer.stop()
            self._streak_leg2_step_timer = None

        grew = previous is not None and current > previous
        self._pending_reveal_days = (current - previous) if grew else 0
        self._revealed_days = 0
        self.update()

        self._last_animated_streak = current
        if not grew:
            self.set_streak_count(current)
            return

        self.set_streak_count(previous)
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.timeout.connect(lambda: self._run_streak_leg2(previous, current))
        timer.start(self._STREAK_PAUSE_MS)
        self._streak_leg2_timer = timer

    def _run_streak_leg2(self, previous: int, current: int):
        """Steps the counter (and, if _pending_reveal_days > 0, one grid cell
        per step) from previous to current, one integer at a time. Total
        duration scales sub-linearly with the day count so a 1-day catch-up
        still feels like the old snappy tick (1 day == LEG2_BASE_MS exactly):
        raw = LEG2_BASE_MS + (sqrt(days) - 1) * LEG2_SCALE_MS, capped at
        LEG2_CAP_MS. Days 1-LEG2_SPEEDUP_AFTER_DAYS keep that pace unmodified;
        beyond that the time PAST the boundary is compressed by
        LEG2_SPEEDUP_FACTOR (continuous at the boundary, not a jump), so a
        large gap (e.g. weeks away) doesn't take proportionally forever and
        reads ~20% snappier than the raw curve. A discrete step timer (not
        a continuous QPropertyAnimation) is used specifically so the displayed
        number and the revealed grid cell change in the exact same frame —
        two independently-timed animations could drift a tick apart."""
        self._streak_leg2_timer = None
        days = current - previous
        if days <= 0:
            self.set_streak_count(current)
            return

        def _raw_total(d):
            return self._STREAK_LEG2_BASE_MS + (d ** 0.5 - 1) * self._STREAK_LEG2_SCALE_MS
        raw = _raw_total(days)
        if days > self._STREAK_LEG2_SPEEDUP_AFTER_DAYS:
            # Days 1-3 keep the original pace; anything beyond is compressed
            # ~20% (applied only to the time PAST the day-3 mark, so the
            # curve stays continuous at the boundary instead of jumping).
            anchor = _raw_total(self._STREAK_LEG2_SPEEDUP_AFTER_DAYS)
            raw = anchor + (raw - anchor) * self._STREAK_LEG2_SPEEDUP_FACTOR
        total_ms = min(self._STREAK_LEG2_CAP_MS, raw)
        step_ms = max(1, int(total_ms / days))

        def _step():
            new_count = self._streak_count + 1
            self.set_streak_count(new_count)
            if self._pending_reveal_days > 0:
                self._revealed_days = min(self._pending_reveal_days, self._revealed_days + 1)
                self.update()
            if new_count >= current:
                self._streak_leg2_step_timer.stop()

        timer = QTimer(self)
        timer.timeout.connect(_step)
        self._streak_leg2_step_timer = timer
        timer.start(step_ms)

    @staticmethod
    def _compute_longest_run(cache: dict) -> set:
        """Longest run of consecutive listened days. On a tie, the most-recent
        run wins (>= keeps the later set). Returns a set of ISO date strings;
        matched against each cell's date in paintEvent, so orientation-independent."""
        listened = sorted(d for d, v in cache.items() if v)   # ISO sorts chronologically
        best: set = set()
        run: list = []
        prev: date | None = None
        for ds in listened:
            try:
                d = date.fromisoformat(ds)
            except ValueError:
                continue
            if prev is not None and (d - prev).days == 1:
                run.append(ds)
            else:
                run = [ds]
            if len(run) >= len(best):
                best = set(run)
            prev = d
        return best

    def paintEvent(self, event):
        from datetime import timedelta
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)

        if self._today is None:
            painter.end()
            return

        N_COLS, N_ROWS = self.N_COLS, self.N_ROWS

        from PySide6.QtGui import QFontMetrics

        # --- top band: fire icon + current-streak number, centered ---
        # Displayed value is the animated count (0 -> current), not the raw
        # streak value directly — see _animate_streak_count / set_streak_count.
        today_iso = self._today.isoformat()
        active = self._cache.get(today_iso, 0) == 1     # listened today => streak active
        info_color = QColor(self._accent)                # accent when active; dimmed when not
        if not active:
            info_color.setAlpha(90)
        info_font = QFont()
        info_font.setPointSize(13)
        info_font.setBold(True)
        num_str = str(self._streak_count)
        numw = QFontMetrics(info_font).horizontalAdvance(num_str)
        icon_sz = 16
        gap = 4
        total = icon_sz + gap + numw
        start_x = (self.width() - total) // 2
        band_mid = self.TOP_PAD // 2
        icon_pm = load_currentcolor_icon("fire.svg", info_color.name(), icon_sz)
        if not active:
            # name() drops alpha; re-apply dimming by painting at reduced opacity.
            painter.setOpacity(0.45)
        painter.drawPixmap(start_x, band_mid - icon_sz // 2, icon_pm)
        painter.setOpacity(1.0)
        painter.setFont(info_font)
        painter.setPen(info_color)
        painter.drawText(
            QRect(start_x + icon_sz + gap, 0, numw + 2, self.TOP_PAD),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            num_str
        )

        # --- left gutter: row date labels (every 3rd row) ---
        # TODO: hover to reveal the missing/skipped row dates (rows without a label).
        # Cascade order: IN (sweep-in True) -> top row leads, cascading downward;
        #                OUT (sweep-in False) -> bottom row leads, cascading upward
        #                (top row last) — the mirror of the IN direction.
        label_font = QFont()
        label_font.setPointSize(9)          # 9pt fits "Jun 10" in the 32px gutter
        painter.setFont(label_font)
        drawn = list(range(0, N_ROWS, 3))
        m = len(drawn)
        sweep_in = self._label_sweep_in
        for rank, r in enumerate(drawn):
            label_date = self._today - timedelta(days=r * N_COLS)   # leftmost (newest) cell of the row
            label = label_date.strftime('%b %d')
            y = self.TOP_PAD + r * (self.CELL + self.GAP)
            # Each label owns the band down to the next label's row (3 cells,
            # or 2 for the last band) — not just its own 14px cell. The band
            # has far more vertical room than a single cell, so anchor the
            # text to the band's top (with a small margin) instead of
            # vertically centering it in 14px, which clipped tall glyphs
            # (e.g. "g" descender in "Aug") against the cell boundary.
            next_r = drawn[rank + 1] if rank + 1 < len(drawn) else N_ROWS
            band_h = (next_r - r) * self.CELL + (next_r - r - 1) * self.GAP
            rect = QRect(0, y - 1, self.GUTTER_W - 3, band_h - 2)
            cascade_pos = rank if sweep_in else (m - 1 - rank)
            local = self._label_local(cascade_pos, m)
            if local <= 0.0:
                continue
            painter.save()
            label_color = QColor(self._label_color)
            label_color.setAlpha(round(255 * local))
            painter.setPen(label_color)
            painter.drawText(rect, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop, label)
            painter.restore()

        # --- cells ---
        for r in range(N_ROWS):
            for c in range(N_COLS):
                day_index = r * N_COLS + c       # 0 = today (top-left)
                cell_date = self._today - timedelta(days=day_index)
                iso = cell_date.isoformat()

                x = self.GUTTER_W + c * (self.CELL + self.GAP)
                y = self.TOP_PAD + r * (self.CELL + self.GAP)

                anim_alpha, anim_scale = _grid_cell_anim(
                    self._reveal_progress, r, c, N_ROWS, N_COLS)

                # Leg-2 tie-in: a not-yet-revealed newest cell paints as plain
                # "not listened" regardless of the real cache/longest-run/
                # finished data, until _revealed_days catches up to it.
                still_pending = day_index < (self._pending_reveal_days - self._revealed_days)
                listened = (not still_pending) and self._cache.get(iso, 0) == 1
                is_longest = (not still_pending) and iso in self._longest_dates
                if is_longest:
                    # Longest run swaps the fill/border roles: the distinct
                    # derived color fills the cell, accent becomes the border.
                    color = QColor(self._longest_fill)
                    color.setAlpha(int(255 * anim_alpha))
                elif listened:
                    color = QColor(self._regular_cell)
                    color.setAlpha(int(255 * anim_alpha))
                elif (iso in self._cache and self._history_start is not None
                      and iso >= self._history_start):
                    color = QColor(self._empty)
                    color.setAlpha(int(255 * anim_alpha))
                else:
                    # Before the first listening day (or no record at all): a faint
                    # accent wash, nearly background.
                    color = QColor(self._accent)
                    color.setAlpha(int(12 * anim_alpha))
                if anim_scale >= 1.0:
                    painter.fillRect(x, y, self.CELL, self.CELL, color)
                elif anim_scale > 0.0:
                    inset = (self.CELL * (1.0 - anim_scale)) / 2.0
                    painter.fillRect(QRectF(x + inset, y + inset,
                                             self.CELL - 2 * inset, self.CELL - 2 * inset), color)

                # Border/dot only once the cell has fully popped to size — avoids
                # a full-size border floating over a still-shrunk "pop" fill.
                if is_longest and anim_alpha > 0 and anim_scale >= 0.999:
                    border = QColor(self._longest_outline)
                    border.setAlpha(int(255 * anim_alpha))
                    painter.save()
                    pen_w = 2
                    pen = QPen(border, pen_w)
                    pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
                    painter.setPen(pen)
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    # Qt strokes QRect edges with a +1 bias on the right/bottom vs.
                    # top/left when unantialiased; using a QRectF inset by half the
                    # pen width on all sides keeps the stroke visually symmetric.
                    half = pen_w / 2
                    rectf = QRectF(x + half, y + half, self.CELL - pen_w, self.CELL - pen_w)
                    painter.drawRect(rectf)
                    painter.restore()

                if (not still_pending) and iso in self._finished and anim_alpha > 0 and anim_scale >= 0.999:
                    # Contrasting dark punch-through so the dot reads on filled cells.
                    dot = QColor(self._longest_dot if is_longest else self._finished_dot)
                    dot.setAlpha(int(255 * anim_alpha))
                    painter.save()
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(dot)
                    # Sharp centered square, matching the grid's unantialiased
                    # crisp-edge rendering.
                    dot_sz = 4
                    dx = x + (self.CELL - dot_sz) // 2
                    dy = y + (self.CELL - dot_sz) // 2
                    painter.drawRect(dx, dy, dot_sz, dot_sz)
                    painter.restore()

        painter.end()


class TasselOverlay(QWidget):
    """Narrow vertical strip pinned at the top-left of the Timeline tab, mostly
    tucked under the tab bar (only a ~7px sliver shows at rest). Click animates
    it down to reveal a centered icon, holds, then retreats — the view switch
    fires at the start of the retreat.

    A decorative TASSEL (cord + bound head + fanned fringe) hangs from the top
    of the tab, threaded through it like a real bookmark ribbon, and drapes
    down into the visible band below the tab bar. The cord swings (idle micro-
    sway + a decaying kick on activation). The whole tassel reads as part of
    the bookmark, not a separate pendulum.

    Click model: a single fixed hit-region (_hit_region) — the tab rect plus a
    tight box around the resting tassel — is the SOLE source of truth for BOTH
    the click test (mousePressEvent) AND the hand cursor (mouseMoveEvent). The
    cursor only shows the hand where a click actually works; there is no dead
    space that lies about being clickable. The region is fixed at the rest
    position (sway is small enough to stay within its slack), so it doesn't
    move under the cursor."""

    # --- tab geometry (unchanged: the tab is still 20x56, peeks 7px, slides
    # the same distance — REST_Y/EXT_Y derive from TASSEL_H and must NOT change) ---
    TASSEL_W = 20
    TASSEL_H = 55
    REST_Y = -(TASSEL_H - 7)    # only ~7px peeks below the tab bar
    EXT_Y = 4
    HOLD_MS = 1200
    SLIDE_MS = 200

    # --- tassel geometry (cord + head + fringe), widget-local coords ---
    SWAY_PAD = 21        # extra width to the RIGHT for the tassel + swing (left edge unchanged)
    CORD_W = 3           # cord stroke width

    # Bead count/radius are rolled once per launch (same "gacha" pattern as
    # the fringe variation caps below): 65% of the time the baseline 6 beads
    # @ 1.6px, the rest split across slightly-more/slightly-smaller options.
    # More beads pairs with a smaller radius so the cord's total beaded
    # texture stays visually consistent across rolls.
    _BEAD_OPTIONS = ((6, 1.6), (7, 1.5), (8, 1.4))
    _BEAD_OPTION_WEIGHTS = (0.65, 0.20, 0.15)
    _HOLE_R = 2.6        # punch-hole radius where the cord threads through the tab
    # Anchor: top-centre of the tab, as if the cord threads through a hole there.
    _ANCHOR_X = TASSEL_W // 2
    _ANCHOR_Y = 4
    # The tassel hangs down-and-right so its body lands in the visible band
    # below the tab bar (the tab itself is mostly tucked at rest). Head sits
    # only slightly right of the anchor (shorter, more vertical cord) rather
    # than far off the tab's right edge.
    _HEAD_X = TASSEL_W - 2    # head sits just past the tab's right edge
    _HEAD_Y = 30              # widget-y of the head top; shorter cord drop
    _HEAD_W = 9               # bound head (wrapped knot) width
    _HEAD_H = 7               # bound head height
    _FRINGE_LEN = 22          # length of the hanging threads
    _FRINGE_SPREAD = 6        # how far the skirt fans out at the bottom (half-width)
    _FRINGE_COUNT = 17        # number of thread lines

    # Individual-thread variation (length + color), so the fringe reads as
    # separate fibers rather than a flat, uniform skirt. Only a minority of
    # threads get treatment — applying it to all of them would just look like
    # a shorter/differently-colored skirt, not "a few threads stand out."
    # Picked once per app launch (random.Random() with no fixed seed, in
    # __init__) and never re-rolled afterwards — varying ACROSS launches adds
    # welcome variety without the per-paint/per-tab-visit flicker that would
    # read as a bug rather than a feature.
    #
    # As of 2026-06-20 the per-thread CAPS themselves are also rolled once per
    # launch ("gacha" roll — see _roll_fringe_caps), skewed toward sane values
    # via random.triangular(low, high, mode) with a rare chance of a much
    # louder result. _FRINGE_LEN_VARY_PX stays a fixed constant (tested: more
    # than ~2px reads as "worn down" rather than "fibrous," no benefit to
    # randomizing it). The values below are the tested sane baseline / mode
    # anchors that _roll_fringe_caps's triangular distributions are built
    # around — they are no longer used directly at runtime.
    _FRINGE_VARY_FRACTION = 0.45   # ~45% of threads get length/color treatment
    _FRINGE_LEN_VARY_PX = 2        # max shortening for a varied thread (px) — fixed, not rolled
    _FRINGE_HUE_VARY = 30          # max hue shift, degrees, for a varied thread
    _FRINGE_LIGHT_VARY = 50        # max value(brightness) shift for a varied thread

    # tassel_head's accent-derived fallback (used only when a theme doesn't
    # set its own tassel_head) gets a much narrower, flat (non-gacha) jitter —
    # "mostly a darker version of accent, sometimes a slightly different hue,"
    # deliberately NOT tied to the fringe's louder per-launch roll.
    _HEAD_VALUE_SCALE_RANGE = (0.35, 0.55)   # accent value (brightness) multiplier
    _HEAD_HUE_VARY = 15                      # max hue jitter, degrees

    # Per-thread fringe animation, restricted to the OUTERMOST threads on
    # each side of the skirt (NOT a random sample across all _FRINGE_COUNT —
    # a random sample reads as the whole skirt subtly shifting together,
    # since "random" thread indices are scattered evenly across the fan and
    # visually blend back into the shared sway; only the threads at the true
    # left/right edges are spatially isolated enough to read as individuals
    # "doing their own thing"). Settled on "phase_lag": reuses the existing
    # shared sway formula, just evaluated at an offset phase per animated
    # thread — cheap (no new state beyond a phase offset per thread, no new
    # trig beyond what _current_sway already does). An "independent" mode
    # (own decoupled oscillator per thread) was A/B tested and dropped — see
    # NOTES.md. The lag applies ONLY to the kick (activation swing), never to
    # idle sway — see _fringe_thread_sway's docstring: lagging idle sway
    # produced a color-blend shimmer between neighboring differently-hued
    # threads (confirmed by live A/B testing 2026-06-20), because idle sway
    # is slow/small enough that the lag reads as a separate competing motion;
    # the kick is fast/large enough that the same lag reads as personality
    # instead.
    _FRINGE_ANIM_EDGE_N = 5            # outermost N threads on EACH side get a phase-lagged KICK
    _FRINGE_ANIM_PHASE_LAG = 1.8       # rad, per-thread stagger (was 0.6 — too subtle to read)

    # --- sway physics constants ---
    _TICK_MS = 33                 # ~30fps, matches CoverCarousel._TICK_MS — used ONLY while a
                                   # kick is actively decaying (see _IDLE_TICK_MS below for why
                                   # idle sway runs far slower than this).
    _DT = _TICK_MS / 1000.0       # kick-tick duration in seconds — kick's own decay/frequency
                                   # math (_kick_t += self._DT) assumes this exact interval, so
                                   # _TICK_MS must stay the timer's interval for the ENTIRE time
                                   # _kick_active is True. Never change _TICK_MS itself; add a
                                   # second interval instead (see _IDLE_TICK_MS) if a different
                                   # rate is ever needed for idle.
    IDLE_AMP = 1.0               # px, barely-noticeable perpetual sway
    IDLE_STEP = 0.03              # _idle_phase increment per _TICK_MS-length tick (~3.5s per
                                   # full cycle at the FAST interval) — see _on_sway_tick for how
                                   # this is scaled when ticking at _IDLE_TICK_MS instead.
    KICK_AMP = 6.0                # px, activation swing amplitude
    KICK_DECAY = 2.2              # exp decay rate (per second)
    KICK_FREQ = 16.0              # rad/s swing frequency (~3 visible cycles before settling)
    _KICK_CLEAR_PX = 0.3          # clear the kick once its ENVELOPE falls below this

    # Idle sway's own tick rate — deliberately much slower than _TICK_MS. Root cause
    # (2026-09-25, see NOTES.md/TODO.md "Continuous ~90% CPU while Stats' Timeline tab is
    # open"): self.update() forces Qt to repaint the WHOLE WA_StyledBackground region this
    # widget sits in, including HourlyHeatmap/StreakGrid's own expensive paintEvent (20-27ms
    # EACH), even though those grids never actually changed — a pure side effect of this
    # widget being non-opaque inside that styled-background region. At _TICK_MS=33ms that
    # cascade fires ~30x/sec continuously while Timeline is open, measured at ~90% sustained
    # CPU. A WA_OpaquePaintEvent fix on the GRIDS was tried and CAUSED A REAL SIGSEGV
    # (crashed inside Qt's own compiled code, from one of the grids' own QPropertyAnimations
    # ticking — see NOTES.md for the coredumpctl trace) — reverted, do not re-attempt without
    # first understanding that crash. This fix instead reduces how often the EXPENSIVE
    # cascade can even fire, without touching the grids' paint contract at all: idle sway
    # (IDLE_AMP is only ±1px total motion — most _TICK_MS-rate ticks were already moving the
    # sway by a sub-pixel amount, i.e. paying the full cascade cost for an invisible change)
    # ticks at this much coarser rate instead. _kick() switches back to the fast _TICK_MS
    # interval immediately (a kick is a real, visible ~6px swing and benefits from
    # smoothness); _on_sway_tick's own envelope-clear switches back to idle-slow once the
    # kick has fully decayed. See _on_sway_tick/_kick/showEvent for the three points that
    # keep the timer's interval and _idle_phase's per-tick step in sync with each other.
    _IDLE_TICK_MS = 150            # ~6.7fps while idle — still smooth for a ±1px sway

    clicked = Signal()

    # Explicit two-tier hue roll (replaces a single wide triangular distribution
    # — measured: triangular(30, 130, 45) has a much longer right tail than left
    # (85deg of span above the mode vs. 15deg below), so the realized rolls
    # skewed loud overall despite 45 being the single most likely value;
    # 100-roll sample came back median 64.5 / mean 67.2, nowhere near "mostly
    # sane." A flat low-probability gate into its own separate range is the
    # explicit, easy-to-reason-about fix: roll the gate first, THEN roll
    # within whichever tier it lands in.
    _HUE_WILD_CHANCE = 0.04        # chance of landing in the wild tier at all
    _HUE_WILD_RANGE = (90, 130)    # wild tier: flat (no skew needed, it's rare already)

    @staticmethod
    def _roll_fringe_caps(rng: random.Random) -> tuple[int, int, float]:
        """Rolls this launch's fringe-variation CAPS (the gacha stage) before
        rolling individual threads against them. hue_vary: 96% of the time a
        sane triangular(30, 70, 45) roll; 4% of the time a flat roll in the
        separate _HUE_WILD_RANGE (90-130) — an explicit two-tier gate rather
        than one continuous distribution, so the wild tier's rarity doesn't
        get diluted by tail mass (see the class comment above). light_vary
        stays a single triangular(30, 50, 45) — that one already behaved.
        _FRINGE_VARY_FRACTION's ceiling derives from where hue_vary landed in
        its OWN tier's range (sane tier maps to [0.45, 0.70]; wild tier maps
        to [0.70, 0.90]), and the actual fraction is triangular-sampled below
        that ceiling, skewed low. Returns (hue_vary, light_vary, vary_fraction)."""
        light_vary = round(rng.triangular(30, 50, 45))
        if rng.random() < TasselOverlay._HUE_WILD_CHANCE:
            wild_low, wild_high = TasselOverlay._HUE_WILD_RANGE
            hue_vary = round(rng.uniform(wild_low, wild_high))
            hue_frac = (hue_vary - wild_low) / (wild_high - wild_low)
            fraction_ceiling = 0.70 + hue_frac * (0.90 - 0.70)
        else:
            hue_vary = round(rng.triangular(30, 70, 45))
            hue_frac = (hue_vary - 30) / (70 - 30)
            fraction_ceiling = 0.45 + hue_frac * (0.70 - 0.45)
        vary_fraction = rng.triangular(0.45, fraction_ceiling, 0.45)
        return hue_vary, light_vary, vary_fraction

    @staticmethod
    def derive_head_fallback(accent: QColor, value_scale: float, hue_delta: int) -> QColor:
        """tassel_head's fallback when a theme doesn't set its own: mostly a
        darker version of accent (value_scale, ~0.35-0.55x), with a small,
        flat (non-gacha) hue jitter — deliberately separate from the fringe's
        louder per-launch roll. Pure function so StatsPanel can roll
        value_scale/hue_delta once per launch independent of TasselOverlay's
        own lifecycle (on_theme_changed may run before self._tassel exists)."""
        h, s, v, a = accent.getHsv()
        new_h = (h + hue_delta) % 360 if h >= 0 else h   # h == -1 for achromatic accent
        new_v = max(0, min(255, round(v * value_scale)))
        return QColor.fromHsv(new_h, s, new_v, a)

    def __init__(self, parent=None):
        super().__init__(parent)
        # Widget is wider (right) and taller (down) than the tab so the tassel
        # has room. Left edge stays at x=0 so the caller's .move(2, REST_Y) and
        # the TASSEL_W/TASSEL_H-derived REST_Y/EXT_Y are intact.
        total_w = self.TASSEL_W + self.SWAY_PAD
        tassel_bottom = self._HEAD_Y + self._HEAD_H + self._FRINGE_LEN + 4
        total_h = max(self.TASSEL_H, tassel_bottom)
        self.setFixedSize(total_w, total_h)
        self._bg = QColor("#9B59B6")
        self._cord_color = QColor("#000000")
        self._head_color = QColor("#000000")
        self._fringe_color = QColor("#000000")
        self._show_tassel = True   # cord/head/fringe decoration only — the tab is ALWAYS shown/clickable
        self._icon: QPixmap | None = None
        self.setMouseTracking(True)   # so mouseMoveEvent fires for the cursor logic
        self._slide = QPropertyAnimation(self, b"pos")
        self._slide.setDuration(self.SLIDE_MS)
        self._slide.setEasingCurve(QEasingCurve.Type.InOutQuad)
        self._on_switch = None
        self._on_retreated_cb = None
        self._busy = False
        self._slide_slot = None

        # Per-thread fringe variation, picked once for this app launch (not
        # re-rolled per tab visit or per paint — see the constants above).
        # _fringe_variation[i] = (len_delta_px, hue_delta_deg, value_delta) or
        # None for an untouched thread (the majority).
        rng = random.Random()
        self._bead_count, self._bead_r = rng.choices(
            self._BEAD_OPTIONS, weights=self._BEAD_OPTION_WEIGHTS, k=1)[0]
        hue_vary, light_vary, vary_fraction = self._roll_fringe_caps(rng)
        self._fringe_variation: list[tuple[float, int, int] | None] = []
        for _ in range(self._FRINGE_COUNT):
            if rng.random() < vary_fraction:
                self._fringe_variation.append((
                    rng.uniform(0, self._FRINGE_LEN_VARY_PX),
                    rng.randint(-hue_vary, hue_vary),
                    rng.randint(-light_vary, light_vary),
                ))
            else:
                self._fringe_variation.append(None)

        # Phase-lagged fringe animation: the outermost _FRINGE_ANIM_EDGE_N
        # threads on EACH side of the skirt (indices 0..N-1 and
        # (count-N)..count-1 — see the class comment above for why edges, not
        # a random sample). Picked once per launch, same as the variation
        # roll above — not tied to it (an edge thread can also independently
        # roll length/color variation, or not).
        n = self._FRINGE_COUNT
        edge_n = min(self._FRINGE_ANIM_EDGE_N, n // 2 if n > 1 else 0)
        anim_indices = list(range(edge_n)) + list(range(n - edge_n, n))
        self._fringe_anim_phase_lag: dict[int, float] = {
            i: rng.uniform(-self._FRINGE_ANIM_PHASE_LAG, self._FRINGE_ANIM_PHASE_LAG)
            for i in anim_indices
        }

        # Sway state — idle (perpetual) and kick (transient, decaying) are kept
        # separate and summed only at paint, so the idle sway runs uninterrupted
        # while a kick decays on top of it.
        self._idle_phase = 0.0
        self._kick_t = 0.0
        self._kick_active = False
        self._sway_timer = QTimer(self)   # parented so Qt cleans it up
        # Starts at the slow idle rate — _kick_active is False here, and _kick()
        # switches to the fast rate itself the moment a real kick actually arrives.
        self._sway_timer.setInterval(self._IDLE_TICK_MS)
        self._sway_timer.timeout.connect(self._on_sway_tick)

    @property
    def _tab_rect(self) -> QRect:
        """The tab's sub-rect within the (larger) widget — the source of truth
        for the tab fill in paintEvent."""
        return QRect(0, 0, self.TASSEL_W, self.TASSEL_H)

    @property
    def _tassel_rect(self) -> QRect:
        """Tight box bounding the resting tassel body (head + fringe), with a
        little slack for sway. Kept separate from the tab so the empty top-
        right corner (right of the tab, above the tassel) is NOT clickable."""
        slack = int(self.KICK_AMP) + 2
        # Right-side slack is decoupled from (and much tighter than) the general
        # slack — the hit zone was too wide to the right of the visible tassel body
        # (tuned live 2026-07-21). The visible fringe ends at
        # _HEAD_X + _HEAD_W + _FRINGE_SPREAD; right_slack offsets the right hit edge
        # from there (negative = pull it 1px INSIDE the fringe edge).
        right_slack = -1
        left = self._HEAD_X - slack
        right = self._HEAD_X + self._HEAD_W + self._FRINGE_SPREAD + right_slack
        top = self._HEAD_Y - 2
        bottom = self._HEAD_Y + self._HEAD_H + self._FRINGE_LEN + 2
        return QRect(left, top, right - left, bottom - top)

    def _in_hit_region(self, pt: QPoint) -> bool:
        """Clickable + hand-cursor test: inside the tab OR inside the tassel
        body — but NOT the empty corners between them. The SOLE source of truth
        for both mousePressEvent and the cursor in mouseMoveEvent, so the hand
        cursor never lies about where a click works. Fixed at the rest position
        (sway slack absorbs the small movement), so it doesn't track under the
        pointer. When the tassel decoration is hidden (set_show_tassel(False)),
        only the tab counts — there's nothing drawn at _tassel_rect to click."""
        if self._tab_rect.contains(pt):
            return True
        return self._show_tassel and self._tassel_rect.contains(pt)

    def set_show_tassel(self, show: bool):
        """Toggles the decorative cord/head/fringe only. The bookmark tab
        itself (the view-switch nav control) is never affected — it's the
        sole hit-target this widget exists for; the tassel is decoration on
        top of it."""
        if show == self._show_tassel:
            return
        self._show_tassel = show
        if not show:
            self._sway_timer.stop()
            self._kick_active = False
            self._kick_t = 0.0
        elif self.isVisible():
            # _kick_active was just unconditionally cleared above the last time this
            # was False->True->False, so always resume at the idle-slow rate here —
            # unlike showEvent's resume, there is no preserved kick state to honor.
            self._sway_timer.setInterval(self._IDLE_TICK_MS)
            self._sway_timer.start()
        self.update()

    def _disconnect_slide(self):
        if self._slide_slot is not None:
            try:
                self._slide.finished.disconnect(self._slide_slot)
            except (RuntimeError, TypeError):
                pass
            self._slide_slot = None

    def set_colors(self, body: QColor):
        self._bg = QColor(body)
        self.update()

    def set_tassel_colors(self, cord: QColor, head: QColor, fringe: QColor):
        self._cord_color = QColor(cord)
        self._head_color = QColor(head)
        self._fringe_color = QColor(fringe)
        self.update()

    def set_icon(self, pm: QPixmap):
        self._icon = pm
        self.update()

    # --- sway driver ---
    def _on_sway_tick(self):
        # Safety net: stop repainting if we're not actually visible, even if a
        # hideEvent was never delivered (tab-stack propagation is not assumed).
        if not self.isVisible():
            return
        if self._kick_active:
            # Fast interval (_TICK_MS) — IDLE_STEP applies as-is, same as before this
            # rate-switching fix existed.
            self._idle_phase += self.IDLE_STEP
        else:
            # Slow interval (_IDLE_TICK_MS) — scale the phase step by how many fast-
            # ticks' worth of wall-clock time this one slow tick actually covers, so
            # the sway's real-world PERIOD stays ~3.5s regardless of sample rate. Not
            # doing this would make the idle sway visibly slow down by the same
            # factor the tick rate dropped by — a real behavior change, not just a
            # resolution change.
            self._idle_phase += self.IDLE_STEP * (self._IDLE_TICK_MS / self._TICK_MS)
        if self._idle_phase > 2 * math.pi:
            self._idle_phase -= 2 * math.pi
        if self._kick_active:
            self._kick_t += self._DT
            # Clear on the ENVELOPE (not the composited value, which zero-crosses
            # every half-cycle and would clear at the first crossing).
            envelope = self.KICK_AMP * math.exp(-self.KICK_DECAY * self._kick_t)
            if envelope < self._KICK_CLEAR_PX:
                self._kick_active = False
                self._kick_t = 0.0
                # Kick has fully decayed — drop back to the slow idle-only rate. Takes
                # effect on the timer's NEXT tick (confirmed live: QTimer.setInterval
                # while running applies to the following timeout, no restart needed).
                self._sway_timer.setInterval(self._IDLE_TICK_MS)
        self.update()

    def _kick(self):
        """Fresh swing impulse. A reset mid-decay snaps to full amplitude (a new
        impulse, not added-to-velocity) — intended for MVP, not a bug."""
        self._kick_t = 0.0
        self._kick_active = True
        # Switch to the fast interval immediately — needed unconditionally, not just
        # when the timer was stopped: idle sway may already be running at the slow
        # _IDLE_TICK_MS interval when a kick arrives, and a real ~6px swing benefits
        # from the fast rate's smoothness. Takes effect on the timer's NEXT tick if
        # already running (confirmed live — see _on_sway_tick's own note).
        self._sway_timer.setInterval(self._TICK_MS)
        if not self._sway_timer.isActive() and self.isVisible():
            self._sway_timer.start()

    def _current_sway(self) -> float:
        sway = self.IDLE_AMP * math.sin(self._idle_phase)
        if self._kick_active:
            sway += (self.KICK_AMP * math.exp(-self.KICK_DECAY * self._kick_t)
                     * math.sin(self.KICK_FREQ * self._kick_t))
        return sway

    def _fringe_thread_sway(self, i: int, base_sway: float) -> float:
        """Per-thread sway for fringe thread index i. Threads NOT selected for
        animation (the majority) just return base_sway unchanged — same
        motion as the head/cord, no extra cost. The outermost edge threads
        (see _fringe_anim_phase_lag, picked once at launch) only get the lag
        applied to the KICK term, never the idle term — confirmed by live
        testing (2026-06-20) that lagging idle sway specifically is what
        produces a color-blend shimmer between neighboring differently-hued
        threads: idle sway is slow/small enough that the lag between
        neighbors reads as a separate competing motion, whereas the kick is
        fast/large enough that the same lag doesn't. So idle stays perfectly
        uniform across all threads (no shimmer source at rest); only an
        active kick gets the per-thread phase offset, where it reads as
        individual threads catching the swing differently rather than as a
        shimmer."""
        if self._kick_active:
            lag = self._fringe_anim_phase_lag.get(i)
            if lag is not None:
                return (self.IDLE_AMP * math.sin(self._idle_phase)
                        + self.KICK_AMP * math.exp(-self.KICK_DECAY * self._kick_t)
                        * math.sin(self.KICK_FREQ * self._kick_t + lag))
        return base_sway

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        # --- tab (unchanged appearance; drawn in _tab_rect, the shared region) ---
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._bg)
        painter.drawRoundedRect(self._tab_rect.adjusted(0, 0, -1, -1), 5, 5)
        if self._icon is not None:
            # Icon sits in the lower portion of the TAB that's revealed when extended.
            iw = self._icon.width()
            ih = self._icon.height()
            ix = (self.TASSEL_W - iw) // 2
            iy = self.TASSEL_H - ih - 7
            painter.drawPixmap(ix, iy, self._icon)

        # --- tassel: cord -> bound head -> fanned fringe (swings with sway) ---
        # Purely decorative — gated on _show_tassel ("Show tassel" in the
        # Stats ⚙ tab). The tab drawn above is NEVER gated: it's the sole
        # click target this widget exists for and must always render/work.
        if not self._show_tassel:
            painter.end()
            return
        sway = self._current_sway()
        # The head is where the cord ends and the fringe begins; sway displaces
        # it (and the fringe below it) sideways, the anchor stays put.
        head_cx = self._HEAD_X + self._HEAD_W / 2 + sway
        head_top = self._HEAD_Y
        head_bottom = self._HEAD_Y + self._HEAD_H

        # Punch hole: where the cord threads through the tab, drawn at the
        # fixed anchor point (it never sways — only the cord/head/fringe
        # below it do). A small dark hollow ring, painted over the tab fill
        # but under the cord, so the cord reads as passing through it rather
        # than just starting at an arbitrary point in space.
        hole_r = self._HOLE_R
        hole_center = QPointF(self._ANCHOR_X, self._ANCHOR_Y)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._bg.darker(160))
        painter.drawEllipse(hole_center, hole_r, hole_r)
        painter.setBrush(self._bg.darker(220))
        painter.drawEllipse(hole_center, hole_r * 0.55, hole_r * 0.55)

        # Cord: a real loop (like a ribbon threaded through the bookmark hole
        # and tied at the top) — not just a bow. The path swings OUT past the
        # head's x-position and slightly UP first, then hooks back down INTO
        # the head from nearly straight above, so the cord arrives vertical
        # rather than diagonal. c1 pushes the curve outward/upward from the
        # anchor (the widest point of the loop). c2 sits directly above
        # head_top_pt (same x — not off to the side) so the curve's tangent at
        # the endpoint points straight down into the head.
        anchor = QPointF(self._ANCHOR_X, self._ANCHOR_Y)
        head_top_pt = QPointF(head_cx, head_top)
        loop_out = self.SWAY_PAD - 6   # how far the loop swings out past the head
        c1 = QPointF(self._ANCHOR_X + loop_out + sway * 0.6,
                     self._ANCHOR_Y - 2)
        c2 = QPointF(head_cx,
                     head_top - self._HEAD_H * 0.8)
        cord = QPainterPath(anchor)
        cord.cubicTo(c1, c2, head_top_pt)
        pen = QPen(self._cord_color, max(1.0, self.CORD_W - 1.5))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(cord)

        # Beads: small filled dots strung along the cord at even path-length
        # intervals, giving it a braided/knotted texture instead of reading as
        # a single smooth plastic strand. A subtle highlight dot (lighter, half
        # the radius, offset up-left) on each bead sells it as a rounded bead
        # rather than a flat circle.
        painter.setPen(Qt.PenStyle.NoPen)
        bead_h, bead_s, bead_v, bead_a = self._cord_color.getHsv()
        bead_highlight = QColor.fromHsv(bead_h, max(0, bead_s - 60), min(255, bead_v + 70), bead_a)
        for i in range(1, self._bead_count + 1):
            t = i / (self._bead_count + 1)
            pt = cord.pointAtPercent(t)
            painter.setBrush(self._cord_color)
            painter.drawEllipse(pt, self._bead_r, self._bead_r)
            painter.setBrush(bead_highlight)
            painter.drawEllipse(
                QPointF(pt.x() - self._bead_r * 0.35, pt.y() - self._bead_r * 0.35),
                self._bead_r * 0.4, self._bead_r * 0.4,
            )

        # Bound head: a small rounded knot (the wrapped binding of the tassel).
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._head_color)
        head_rect = QRectF(head_cx - self._HEAD_W / 2, head_top,
                           self._HEAD_W, self._HEAD_H)
        painter.drawRoundedRect(head_rect, 2.5, 2.5)

        # Fringe: a fan of fine threads hanging from the head, widening into a
        # skirt at the bottom. The sway tilts the whole fan. A minority of
        # threads (see _fringe_variation, picked once at launch) are slightly
        # shorter and/or hue/brightness-shifted, so the skirt reads as
        # individual fibers rather than one flat-colored shape.
        fringe_pen = QPen(self._fringe_color, 1)
        fringe_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        n = self._FRINGE_COUNT
        base_h, base_s, base_v, base_a = self._fringe_color.getHsv()
        for i in range(n):
            frac = (i / (n - 1)) - 0.5 if n > 1 else 0.0   # -0.5..0.5
            variation = self._fringe_variation[i] if i < len(self._fringe_variation) else None
            length = self._FRINGE_LEN
            if variation is not None:
                len_delta, hue_delta, value_delta = variation
                length -= len_delta
                fringe_pen.setColor(QColor.fromHsv(
                    (base_h + hue_delta) % 360,
                    base_s,
                    max(0, min(255, base_v + value_delta)),
                    base_a,
                ))
            else:
                fringe_pen.setColor(self._fringe_color)
            painter.setPen(fringe_pen)
            top = QPointF(head_cx + frac * (self._HEAD_W - 2), head_bottom)
            # Threads splay outward and the whole skirt leans with the sway.
            # A few edge threads (see _fringe_thread_sway) catch the KICK
            # swing slightly differently — idle sway stays perfectly uniform
            # (see that method's docstring for why).
            thread_sway = self._fringe_thread_sway(i, sway)
            bottom = QPointF(head_cx + frac * 2 * self._FRINGE_SPREAD + thread_sway * 0.5,
                             head_bottom + length)
            painter.drawLine(top, bottom)

        painter.end()

    def showEvent(self, event):
        super().showEvent(event)
        if self._show_tassel and not self._sway_timer.isActive():
            # _kick_active survives a hide/show cycle by design (see hideEvent's own
            # docstring — the transport-bar blur grab hides/shows this widget every
            # ~64ms, and a kick decaying over ~1s must not be wiped by that churn).
            # Resume at whichever interval matches that preserved state, not
            # unconditionally the slow idle rate — a kick still decaying when this
            # widget was last hidden needs to resume fast, not idle-slow.
            self._sway_timer.setInterval(
                self._TICK_MS if self._kick_active else self._IDLE_TICK_MS
            )
            self._sway_timer.start()

    def hideEvent(self, event):
        """Pause the sway timer, but PRESERVE the kick.

        Do NOT reset _kick_active/_kick_t here (found live 2026-07-27: with blur
        on, clicking the bookmark produced no swing at all — it stayed stiff —
        while the idle sway kept working). The transport-bar blur grab hides and
        re-shows the open panel roughly every 64ms
        (TransportBarBlurOverlay._grab_and_blur), and that propagates a real
        hideEvent down to this widget. The kick decays over ~1s, so clearing it
        here wiped every click's impulse within 64ms — long before it could be
        seen. The idle sway survived only because _idle_phase is not reset here,
        which is exactly why the symptom was "gentle resting sway, no swing on
        click".

        There is nothing to clean up: _kick_active decays to False on its own via
        the envelope check in _on_sway_tick, and showEvent restarts the timer, so
        a genuinely hidden widget simply resumes where it left off.
        """
        super().hideEvent(event)
        self._sway_timer.stop()

    def mousePressEvent(self, event):
        # The bookmark tab AND the tassel body are clickable; the empty corners
        # between/around them are not. Same source of truth the cursor uses, so
        # the hand never lies about where a click works.
        if self._in_hit_region(event.position().toPoint()):
            self.clicked.emit()
        else:
            event.ignore()

    def mouseMoveEvent(self, event):
        # Hand cursor ONLY where a click actually does something; default arrow
        # elsewhere on the widget (so no dead space shows a misleading hand).
        if self._in_hit_region(event.position().toPoint()):
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        else:
            self.unsetCursor()

    def leaveEvent(self, event):
        # Only clear the hand cursor on a GENUINE mouse-out (widget still visible).
        # When blur is on, transport_bar_blur._grab_and_blur hides then re-shows the
        # whole Stats panel ~5×/sec to grab the transport bar behind it, and each
        # hide delivers a SYNTHETIC leaveEvent to this descendant tassel while it is
        # mid-hide (isVisible() False) — with no mouseMoveEvent on re-show to restore
        # the cursor. Unsetting on those cleared the hand 5×/sec, making the cursor
        # visibly "shaky" under blur (confirmed live 2026-07-21: 85 synthetic
        # vis=False leaves vs. 1 real vis=True leave in one hover). Guarding on
        # isVisible() lets the hand survive the hide/show churn while a real
        # mouse-out (fired while still visible) still clears it correctly.
        if self.isVisible():
            self.unsetCursor()

    @property
    def is_busy(self) -> bool:
        """True from the moment a play() cycle starts until the bookmark is
        fully retreated at rest. Callers that trigger a parallel transition
        alongside the bookmark animation (see StatsPanel._on_tassel_clicked)
        must check this BEFORE doing anything — play() itself already no-ops
        on repeat clicks, but a caller that unconditionally kicks off its own
        side effect regardless of play()'s return would still re-trigger that
        side effect on every click, even though the bookmark visually ignored
        it. Multiple overlapping StatsPanel transitions racing over the same
        grid visibility/state is what produced the indefinite hang."""
        return self._busy

    def play(self, on_switch, on_retreated=None):
        """Slide down (reveal) -> hold -> at retreat start call on_switch()
        if given -> slide back up -> at rest call on_retreated() if given.
        Ignores clicks while a cycle is in flight. Callers that need the
        switch to fire on click rather than at retreat can pass None for
        on_switch and invoke their callback separately."""
        if self._busy:
            return
        self._busy = True
        self._on_switch = on_switch
        self._on_retreated_cb = on_retreated
        self.raise_()
        x = self.x()
        self._slide.stop()
        self._slide.setStartValue(QPoint(x, self.REST_Y))
        self._slide.setEndValue(QPoint(x, self.EXT_Y))
        self._disconnect_slide()
        self._slide_slot = self._on_extended
        self._slide.finished.connect(self._on_extended)
        self._slide.start()
        self._kick()   # swing impulse on slide-down (orthogonal to _busy/callbacks)

    def _on_extended(self):
        self._disconnect_slide()
        QTimer.singleShot(self.HOLD_MS, self._retreat)

    def _retreat(self):
        # Fire the switch as the tassel starts tucking in, so the panel is
        # already changing while the tassel retreats.
        self._kick()   # swing impulse on retreat (orthogonal to _busy/callbacks)
        if self._on_switch is not None:
            self._on_switch()
            self._on_switch = None
        x = self.x()
        self._slide.stop()
        self._slide.setStartValue(QPoint(x, self.EXT_Y))
        self._slide.setEndValue(QPoint(x, self.REST_Y))
        self._disconnect_slide()
        self._slide_slot = self._on_retreated
        self._slide.finished.connect(self._on_retreated)
        self._slide.start()

    def _on_retreated(self):
        self._disconnect_slide()
        self._busy = False
        if self._on_retreated_cb is not None:
            cb = self._on_retreated_cb
            self._on_retreated_cb = None
            cb()


class _ThemedSpinBox(QSpinBox):
    """Draws its own up/down triangles instead of relying on QSpinBox::up-button/::down-button
    QSS. Same root cause and same fix shape as library.py's `_ThemedComboBox` (see that class's
    own docstring): on this app's target desktop (KDE/Plasma, Wayland, Fusion style), the native
    style paints its own arrow glyph into these sub-controls regardless of QSS — the buttons
    rendered as plain solid-color rectangles with no arrow indicating direction at all (live-
    reported 2026-09-09, day_start_spin — the app's only QSpinBox; confirmed live across 10+
    themes with the fix below, not just the one theme first tested). Paints the base control
    (background/border/text/buttons) normally via the style — only the two arrow glyphs are
    added on top, so the working parts of the native paint (button hover/press feedback) are
    untouched, same as _ThemedComboBox leaves its own base paint alone.

    The control's top-right/bottom-right corners (QSS `border-radius: 4px` on QSpinBox itself)
    are NOT drawn by the native style at all — confirmed live (2026-09-09) as PRE-EXISTING,
    present even with the triangle painting below fully removed, so it is not something this
    class's own paint caused (an earlier version here also tried an inset fillRect matching
    _ThemedComboBox's corner_clearance trick, on the theory that IT was squaring the corners
    off — that theory was live-tested and disproven, so that fillRect was removed rather than
    kept as a no-op). QSpinBox::up-button/::down-button's QSS has no border-radius of its own
    and the native style paints their background as a flat rectangle spanning the CONTROL's
    full rounded corner, covering where the curve should be. Fixed by explicitly re-drawing
    the missing curve: after the native paint, redraw the whole control's rounded-rect BORDER
    on top, which paints over the flat-rectangle edge with the correct curve and leaves
    everything else (backgrounds, text, the buttons' own fill) untouched."""

    def __init__(self, panel: "StatsPanel", parent=None):
        super().__init__(parent)
        self._panel = panel

    def stepBy(self, steps):
        # QAbstractSpinBox.stepBy selects the line edit's full text AFTER updating the value
        # (confirmed: a valueChanged-connected deselect() gets clobbered by this trailing
        # select-all, live-reported 2026-09-18 as an unwanted highlight flash on every
        # arrow-button click). deselect() here, after the base implementation, runs after
        # that select-all instead of before it.
        super().stepBy(steps)
        self.lineEdit().deselect()

    def focusInEvent(self, event):
        # Keyboard Tab-in also native-selects the full text; same fix, different trigger.
        super().focusInEvent(event)
        self.lineEdit().deselect()

    def textFromValue(self, value: int) -> str:
        """Display-only: 0-23 shows as 'H:00' (an hour, not a bare count) — the stored/emitted
        value stays a plain int via valueFromText below, so config/signal wiring is untouched."""
        return f"{value}:00"

    def valueFromText(self, text: str) -> int:
        # Accept either "14" or "14:00" typed directly — split on ':' and parse the hour part.
        try:
            return int(text.split(':')[0].strip())
        except ValueError:
            return self.value()

    def paintEvent(self, event):
        super().paintEvent(event)
        accent = self._panel._accent_color
        opt = QStyleOptionSpinBox()
        self.initStyleOption(opt)
        up_rect = self.style().subControlRect(
            QStyle.ComplexControl.CC_SpinBox, opt, QStyle.SubControl.SC_SpinBoxUp, self)
        down_rect = self.style().subControlRect(
            QStyle.ComplexControl.CC_SpinBox, opt, QStyle.SubControl.SC_SpinBoxDown, self)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        # Redraw the control's own rounded border on top of whatever the native buttons just
        # flat-painted over its top-right/bottom-right corners — see the class docstring for
        # why this, not a fillRect inset, is the actual fix. border_color/radius match the
        # QSpinBox QSS rule's own `border: 1px solid {accent}` / `border-radius: 4px` exactly,
        # so this reads as a continuation of that border, not a second, different-looking one.
        painter.setPen(QPen(accent, 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        border_rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.drawRoundedRect(border_rect, 4, 4)
        painter.setPen(Qt.PenStyle.NoPen)
        # Live-reported 2026-09-09: an accent-colored triangle washed out to near-invisible on
        # HOVER, since the button's own hover background (QSpinBox::up-button:hover, themes.py)
        # is ALSO accent — same color as the triangle, painted on top of itself. Needs a color
        # that stays visibly darker than both the resting (accent_dark) and hover (accent)
        # button backgrounds, not tied to either — see on_theme_changed's own comment for why
        # this reads _spinbox_arrow_color instead of `accent`.
        painter.setBrush(self._panel._spinbox_arrow_color)
        # Centered on each button's own rect BY CENTROID, not by a naive cy±half-height offset
        # around rect.center(): a triangle's centroid sits 1/3 of the way from its base to its
        # apex, not at the midpoint of its bounding box, so cy±h alone leaves the visible shape
        # off-center by (base_to_apex_span)/3 - h — confirmed by the live report ("not centered
        # horizontally and vertically"). Half-width/half-height define the triangle's own SIZE;
        # the vertical placement is then solved so the three vertices' average y lands exactly
        # on cy, for both orientations.
        tri_half_w, tri_half_h = 3, 2
        h_total = 2 * tri_half_h
        # Centroid sits h_total/3 from the base toward the apex — placing the base at
        # cy + h_total/3 (up) or cy - h_total/3 (down) makes the CENTROID land exactly on cy.
        base_offset = h_total / 3
        # Live-measured nudge (2026-09-09): the centroid math above is geometrically correct
        # but the RESULT still read as off-center against the actual rendered button — Pryme's
        # own eyes, not re-derived. +1 right for both; the up/down arrows need DIFFERENT y
        # nudges (settled at +2/+0) since the two buttons are not symmetric around their shared
        # boundary — tuned in several live rounds, not derived.
        nudge_x = 1
        nudge_y_up, nudge_y_down = 2, 0
        for rect, is_up in ((up_rect, True), (down_rect, False)):
            cx = rect.center().x() + nudge_x
            cy = rect.center().y() + (nudge_y_up if is_up else nudge_y_down)
            if is_up:
                base_y = cy + base_offset
                points = [QPoint(cx - tri_half_w, round(base_y)),
                          QPoint(cx + tri_half_w, round(base_y)),
                          QPoint(cx, round(base_y - h_total))]
            else:
                base_y = cy - base_offset
                points = [QPoint(cx - tri_half_w, round(base_y)),
                          QPoint(cx + tri_half_w, round(base_y)),
                          QPoint(cx, round(base_y + h_total))]
            painter.drawPolygon(QPolygon(points))
        painter.end()


def _next_streak_rollover(day_start_hour: int) -> datetime:
    """Wall-clock instant at which the adjusted streak-grid day next advances."""
    from datetime import timedelta
    now = datetime.now()
    adjusted_today = (now - timedelta(hours=day_start_hour)).date()
    return (datetime.combine(adjusted_today + timedelta(days=1), datetime.min.time())
            + timedelta(hours=day_start_hour))


class StatsPanel(QWidget):
    def __init__(self, db, config, parent=None):
        super().__init__(parent)
        self.db = db
        self.config = config
        self.setObjectName("stats_panel")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self._accent_color = QColor("#9B59B6")
        self._spinbox_arrow_color = QColor("#1A1A1A")
        self._tassel_body_color = QColor("#9B59B6")
        self._tassel_icon_color = QColor("#000000")
        self._tassel_cord_color = QColor("#000000")
        self._tassel_head_color = QColor("#000000")
        self._tassel_fringe_color = QColor("#000000")
        # tassel_head's accent-derived fallback jitter, rolled once per app
        # launch (only used when a theme doesn't set its own tassel_head —
        # see TasselOverlay.derive_head_fallback). Rolled here, not in
        # TasselOverlay, because on_theme_changed can run before self._tassel
        # exists.
        head_rng = random.Random()
        self._head_value_scale = head_rng.uniform(*TasselOverlay._HEAD_VALUE_SCALE_RANGE)
        self._head_hue_delta = head_rng.randint(
            -TasselOverlay._HEAD_HUE_VARY, TasselOverlay._HEAD_HUE_VARY)
        self._placeholder_color = "#888888"
        self._active_days: list[str] = []
        self._current_day_index: int = 0
        self._active_weeks: list[str] = []
        self._current_week_index: int = 0
        self._active_months: list[str] = []
        self._current_month_index: int = 0
        self._cached_active_days = None
        self._cached_active_weeks = None
        self._cached_active_months = None
        # Rebuild-avoidance guard for the Day/Week/Month row lists. Each maps
        # the currently-BUILT period label to the row-content signature (see
        # _period_rows_signature) that produced it — so revisiting the same
        # period (tab switch back, prev-then-next, wheel scroll back) can
        # skip the deleteLater()+rebuild cycle entirely when nothing that
        # affects rendering has changed. Same shape as FinishedScrollRow's
        # own _current_sig guard (see set_items) — deliberately mirrored, not
        # reinvented. Keyed by period label (not just "last one shown") so a
        # single label->signature pair is all that's needed per tab: a period
        # switch always rebuilds (different label), and only an exact-period
        # revisit with an unchanged signature short-circuits.
        self._day_built_period = None
        self._day_built_sig = None
        self._week_built_period = None
        self._week_built_sig = None
        self._month_built_period = None
        self._month_built_sig = None
        self._assets_dir: str = os.path.join(os.path.dirname(__file__), "..", "assets")
        self._assets_dir = os.path.normpath(self._assets_dir)
        self._build_ui()
        COVERS.in_use.append(self._ids_in_lists)
        self._eager_warm_stats_history_covers()
        self._streak_rollover_timer: QTimer | None = None
        self._arm_streak_rollover_timer()

    @staticmethod
    def _format_duration(seconds: float) -> str:
        h = int(seconds // 3600)
        m = round((seconds % 3600) / 60)
        if m == 60:
            h += 1
            m = 0
        if h > 0:
            return f"{h}h {m}m"
        return f"{m}m"

    def _build_overall_tab(self) -> QWidget:
        widget = QWidget()
        outer = QVBoxLayout(widget)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Scrollable content area (bar chart + stats grid)
        scroll = QScrollArea()
        scroll.setObjectName("stats_scroll_area")
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        # Adding the Sprints rows (2026-08-11) pushed content a few px past the
        # panel's fixed height, surfacing a vertical scrollbar for the first time.
        # Confirmed live that this overflow is only a few pixels — deliberately
        # forced off rather than trimming spacing to fit; matches this tab's own
        # prior no-scrollbar behavior. Day/Week/Month's own scroll areas
        # (StatsRowListView) are a different, intentionally-scrollable case and
        # keep ScrollBarAlwaysOn — not touched by this change.
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        # ScrollBarAlwaysOff only hides the scrollbar WIDGET — the QScrollArea
        # still responds to mouse-wheel input, so the few px of overflow content
        # was still reachable by scrolling with no visible affordance. No-op the
        # wheel event on just this scroll area (not the whole panel — Day/Week/
        # Month's own scroll areas must keep working) so it's genuinely inert,
        # not just visually hidden. Matches this file's existing instance-
        # attribute wheelEvent-assignment convention (see _day_wheel/_week_wheel/
        # _month_wheel).
        scroll.wheelEvent = lambda event: event.ignore()
        # QScrollArea's Qt DEFAULT focus policy is StrongFocus (unlike a plain QWidget's
        # NoFocus) — a click anywhere in the body (Overall's stat grid/labels, none of which
        # are themselves focusable) was granting real Qt focus to THIS container, silently,
        # since nothing here overrode it. This was always true but never mattered before Stats
        # joined the keyboard-focus-ownership system (2026-09-08/09) — nothing cared where
        # focus landed in Stats until then. Now it has two real consequences, both live-
        # reported 2026-09-09: (1) a click stealing focus off the tab bar broke arrow-key tab
        # cycling entirely (_handle_stats_arrows only acts when `focus is tab_bar`), and (2)
        # QAbstractScrollArea's native "keep the focused widget visible" auto-scroll could
        # nudge the few px of forced-off overflow into view on click/drag with no scrollbar
        # ever shown — read as "the panel can be nudged as if there was a scrollbar" even
        # though the scrollbar itself was correctly hidden and wheel-inert. This container is
        # a structural wrapper, never meant to be a real keyboard stop (see panels.py's
        # panel_tab_widgets, which already excludes every QScrollArea in Stats from the Tab
        # cycle for the identical reason) — NoFocus here closes the gap that exclusion alone
        # didn't, since Tab-cycle membership and raw click-to-focus are two different things.
        scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        scroll_content = QWidget()
        scroll_layout = QVBoxLayout(scroll_content)
        scroll_layout.setContentsMargins(10, 10, 10, 10)
        scroll_layout.setSpacing(8)

        self._bar_chart = BarChartWidget()
        self._bar_chart.date_clicked.connect(self._on_bar_date_clicked)
        scroll_layout.addWidget(self._bar_chart)

        grid_container = QWidget()
        grid = QGridLayout(grid_container)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(6)

        rows = [
            ("Listening time",  "—"),
            ("Books",   "—"),
            ("Sessions",        "—"),
            ("Longest session", "—"),
            ("Last session",    "—"),
            ("Average session", "—"),
            ("Current streak",  "—"),
            ("Longest streak",  "—"),
            ("Sprints",  "—"),
            ("Average successful sprint",  "—"),
        ]

        self._overall_value_labels = []
        for i, (key, default) in enumerate(rows):
            key_lbl = QLabel(key)
            key_lbl.setObjectName("stats_key_label")
            val_lbl = QLabel(default)
            val_lbl.setObjectName("stats_value_label")
            grid.addWidget(key_lbl, i, 0, Qt.AlignmentFlag.AlignLeft)
            grid.addWidget(val_lbl, i, 1, Qt.AlignmentFlag.AlignLeft)
            self._overall_value_labels.append(val_lbl)

        scroll_layout.addWidget(grid_container)
        scroll_layout.addStretch()
        scroll.setWidget(scroll_content)
        outer.addWidget(scroll, stretch=1)

        self._finished_section = QWidget()
        self._finished_section.setObjectName("stats_finished_section")
        finished_layout = QVBoxLayout(self._finished_section)
        finished_layout.setContentsMargins(4, 4, 4, 4)
        finished_layout.setSpacing(4)

        finished_header = QLabel("Recently finished")
        finished_header.setObjectName("settings_header")
        finished_layout.addWidget(finished_header)

        self._finished_scroll_row = FinishedScrollRow(self._assets_dir)
        finished_layout.addWidget(self._finished_scroll_row)

        outer.addWidget(self._finished_section)
        self._finished_section.hide()
        return widget

    def on_theme_changed(self, theme: dict):
        from ..themes import _resolve_theme
        theme = _resolve_theme(theme)
        self._accent_color = QColor(theme.get("accent", "#9B59B6"))
        # day_start_spin's up/down arrow triangles (_ThemedSpinBox) — must stay visible
        # against BOTH the button's resting background (accent_dark) and its hover background
        # (accent), so it can't be tied to either; live design call 2026-09-09: try bg_main
        # first (the app's own dark background tone, not derived from accent at all).
        self._spinbox_arrow_color = QColor(theme.get("bg_main", "#1A1A1A"))
        # bookmark_body/bookmark_icon are independently overridable; their
        # fallbacks reproduce the original derivations exactly.
        accent_light = theme.get("accent_light", "#9B59B6")
        bookmark_body_fallback = QColor.fromHsv(
            self._accent_color.hue(), int(self._accent_color.saturation() * 0.35),
            self._accent_color.value(), self._accent_color.alpha())
        self._tassel_body_color = QColor(theme.get("bookmark_body", bookmark_body_fallback))
        self._tassel_icon_color = QColor(theme.get("bookmark_icon", theme.get("accent_dark", theme.get("bg_main", "#000000"))))
        # tassel_fringe falls back to accent_light; cord/head fall back to
        # tassel_fringe (so setting only tassel_fringe recolors the whole tassel).
        fringe_color = QColor(theme.get("tassel_fringe", accent_light))
        self._tassel_cord_color = QColor(theme.get("tassel_cord", fringe_color))
        head_fallback = TasselOverlay.derive_head_fallback(
            self._accent_color, self._head_value_scale, self._head_hue_delta)
        self._tassel_head_color = QColor(theme.get("tassel_head", head_fallback))
        self._tassel_fringe_color = fringe_color
        self._placeholder_color = theme.get(
            'placeholder_stats',
            theme.get('placeholder_cover',
                theme.get('library_narrator', theme.get('text', '#888888')))
        )
        if hasattr(self, '_bar_chart'):
            self._bar_chart.set_accent_color(self._accent_color)
        if hasattr(self, '_heatmap'):
            self._heatmap.set_accent_color(self._accent_color)
        if hasattr(self, '_streak_grid'):
            self._streak_grid.apply_theme(theme)
        if hasattr(self, '_tassel'):
            self._tassel.set_colors(self._tassel_body_color)
            self._tassel.set_tassel_colors(
                self._tassel_cord_color, self._tassel_head_color, self._tassel_fringe_color)
            self._update_tassel_icon()
        if hasattr(self, 'tabs') and hasattr(self, '_settings_svg_path'):
            self.tabs.setTabIcon(5, self._make_settings_icon(theme))
        # Re-render placeholder pixmaps on all existing rows so the color
        # updates immediately without requiring a full tab rebuild.
        if not hasattr(self, '_finished_scroll_row'):
            return
        color = self._placeholder_color
        # Scroll-edge arrow overlay: stats_carousel_stripe (optional,
        # per-theme override), falling back to accent_dark — tried deriving
        # from bg_main luminance (and before that, a flat black/white pick
        # by background lightness) but both were rejected live across
        # themes (too smudgy, too harsh, or unrelated to the panel's own
        # palette). accent_dark is a real theme color, not a derived guess,
        # and is generally dark enough for white text; themes that need a
        # different stripe color can set stats_carousel_stripe directly.
        stripe_color = QColor(theme.get("stats_carousel_stripe", theme.get("accent_dark", theme.get("accent", "#1a1a1a"))))
        arrow_overlay_rgb = (stripe_color.red(), stripe_color.green(), stripe_color.blue())
        arrow_text_rgb = (255, 255, 255)
        for attr in ('_finished_scroll_row', '_day_finished_scroll',
                     '_week_finished_scroll', '_month_finished_scroll'):
            scroll_row = getattr(self, attr, None)
            if scroll_row is not None:
                scroll_row.set_arrow_colors(arrow_overlay_rgb, arrow_text_rgb)
                for widget in self._iter_finished_thumbs(scroll_row):
                    widget.update_placeholder_color(color)
        # Day/Week/Month all use StatsRowDelegate now (Month joined 2026-08-09,
        # completing the migration) — no BookDayRow widgets left to iterate
        # via _iter_day_rows for placeholder-color updates; re-derive theme
        # colors and repaint via the delegate directly instead.
        # set_placeholder_color separately covers the placeholder-pixmap cache
        # (mirrors update_placeholder_color's own color-changed check).
        for prefix in self._STATS_DELEGATE_PREFIXES:
            delegate = getattr(self, f'{prefix}_delegate', None)
            if delegate is None:
                continue
            delegate._apply_theme(theme)
            delegate.set_placeholder_color(color)
            list_view = getattr(self, f'{prefix}_list_view', None)
            if list_view is not None:
                list_view.viewport().update()

    def _make_settings_icon(self, theme: dict) -> QIcon:
        color = QColor(theme.get("text", "#ffffff"))
        with open(self._settings_svg_path, 'r') as f:
            svg_data = f.read()
        svg_data = re.sub(r'fill="[^"]*"', f'fill="{color.name()}"', svg_data)
        from PySide6.QtSvg import QSvgRenderer
        from PySide6.QtCore import QByteArray
        renderer = QSvgRenderer(QByteArray(svg_data.encode()))
        size = self.tabs.iconSize()
        pixmap = QPixmap(size)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        renderer.render(painter)
        painter.end()
        return QIcon(pixmap)

    def _set_session_label(self, label, seconds, title, session_start_iso):
        if not title:
            label.setText("—")
            label.setToolTip("")
            return
        dur = self._format_duration(seconds)
        max_title_w = 18
        display_title = title if len(title) <= max_title_w else title[:max_title_w - 1] + "…"
        label.setText(f"{dur} · {display_title}")
        if session_start_iso:
            try:
                dt = datetime.fromisoformat(session_start_iso)
                label.setToolTip(dt.strftime("%b %d, %Y  %H:%M"))
            except ValueError:
                label.setToolTip("")
        else:
            label.setToolTip("")

    def refresh_overall(self):
        day_start = self.config.get_day_start_hour()
        stats = self.db.get_overall_stats(day_start)
        self._overall_value_labels[0].setText(self._format_duration(stats['total_seconds']))
        self._overall_value_labels[1].setText(
            f"{stats['books_started']} started · {stats['books_finished']} finished"
        )
        self._overall_value_labels[2].setText(str(stats['total_sessions']))
        days = self.db.get_last_n_days(7, day_start)
        self._bar_chart.set_data(days)

        self._set_session_label(
            self._overall_value_labels[3],
            stats['longest_session_seconds'],
            stats['longest_session_title'],
            stats['longest_session_start'],
        )
        self._set_session_label(
            self._overall_value_labels[4],
            stats['last_session_seconds'],
            stats['last_session_title'],
            stats['last_session_start'],
        )

        # Avg session
        self._overall_value_labels[5].setText(
            self._format_duration(stats['avg_session_seconds'])
        )

        # Recently finished books
        finished = self._inject_active_covers(self.db.get_recently_finished(limit=20))
        self._finished_scroll_row.set_items(finished, self._on_book_row_clicked, self._placeholder_color)
        if finished:
            self._finished_section.show()
        else:
            self._finished_section.hide()

        # Streaks

        streaks = self.db.get_streaks(self.config.get_day_start_hour())
        self._overall_value_labels[6].setText(f"{streaks['current']} days")
        self._overall_value_labels[7].setText(f"{streaks['longest']} days")

        # Sprints
        self._overall_value_labels[8].setText(
            f"{stats['sprints_started']} started · {stats['sprints_finished']} finished"
        )
        avg_sprint_s = stats['avg_sprint_s']
        self._overall_value_labels[9].setText(
            "—" if avg_sprint_s is None else self._format_duration(avg_sprint_s)
        )

    def _build_options_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(10, 0, 10, 10)
        layout.setSpacing(6)

        accel_header = QLabel("Period scroll acceleration")
        accel_header.setObjectName("settings_header")
        layout.addWidget(accel_header)

        accel_row = QHBoxLayout()
        self._accel_scroll_buttons = {}
        for state in ["On", "Off"]:
            btn = QPushButton(state)
            btn.setObjectName("pattern_button")
            btn.clicked.connect(lambda _, s=state: self._set_accel_scroll(s == "On"))
            accel_row.addWidget(btn)
            self._accel_scroll_buttons[state] = btn
        accel_row.addStretch()
        layout.addLayout(accel_row)
        self._update_accel_scroll_buttons()

        timeline_header = QLabel("Default timeline view")
        timeline_header.setObjectName("settings_header")
        layout.addWidget(timeline_header)

        timeline_row = QHBoxLayout()
        self._timeline_view_buttons = {}
        for state in ["Streak", "Heatmap"]:
            btn = QPushButton(state)
            btn.setObjectName("pattern_button")
            btn.clicked.connect(lambda _, s=state: self._set_default_timeline_view(s))
            timeline_row.addWidget(btn)
            self._timeline_view_buttons[state] = btn
        timeline_row.addStretch()
        layout.addLayout(timeline_row)
        self._update_timeline_view_buttons()

        tassel_header = QLabel("Show tassel")
        tassel_header.setObjectName("settings_header")
        layout.addWidget(tassel_header)

        tassel_row = QHBoxLayout()
        self._show_tassel_buttons = {}
        for state in ["On", "Off"]:
            btn = QPushButton(state)
            btn.setObjectName("pattern_button")
            btn.clicked.connect(lambda _, s=state: self._set_show_tassel(s == "On"))
            tassel_row.addWidget(btn)
            self._show_tassel_buttons[state] = btn
        tassel_row.addStretch()
        layout.addLayout(tassel_row)
        self._update_show_tassel_buttons()

        # Moved to LAST of the settings rows 2026-09-08 (was first) — Pryme's call: it's the
        # hardest control on this tab to give a clear keyboard-cursor indicator to (a fill
        # highlight wouldn't read as "here" the way it does on a button, since moving keyboard
        # focus into a QSpinBox already highlights its own text natively — see
        # PanelManager.stats_tab_button_rows's docstring for the arrow-nav row this becomes).
        # Header on its own line, matching every other setting on this tab (was inline with the
        # spinbox in one QHBoxLayout — the odd one out until this pass).
        day_header = QLabel("Day starts at")
        day_header.setObjectName("settings_header")
        layout.addWidget(day_header)

        pref_row = QHBoxLayout()
        self.day_start_spin = _ThemedSpinBox(self)
        self.day_start_spin.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.day_start_spin.setRange(0, 23)
        self.day_start_spin.setValue(self.config.get_day_start_hour())
        self.day_start_spin.valueChanged.connect(self.config.set_day_start_hour)
        self.day_start_spin.valueChanged.connect(self._on_day_start_hour_changed)
        self.day_start_spin.setFixedWidth(56)
        pref_row.addWidget(self.day_start_spin)
        pref_row.addStretch()
        layout.addLayout(pref_row)

        layout.addStretch()

        self._reset_confirm_label = QLabel("CONFIRM TO DELETE ALL LISTENING HISTORY")
        self._reset_confirm_label.setObjectName("book_detail_confirm_remove")
        self._reset_confirm_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._reset_confirm_label.setCursor(Qt.CursorShape.PointingHandCursor)
        self._reset_confirm_label.setFixedHeight(28)
        self._reset_confirm_label.mousePressEvent = lambda _: self._on_reset_stats_confirmed()
        self._reset_confirm_label.setVisible(False)
        layout.addWidget(self._reset_confirm_label)

        layout.addSpacing(3)
        self._reset_stats_btn = QPushButton("Reset all listening stats")
        self._reset_stats_btn.setObjectName("stats_reset_btn")
        self._reset_stats_btn.clicked.connect(self._on_reset_stats)
        layout.addWidget(self._reset_stats_btn)

        self._reset_cancel_timer: QTimer | None = None

        return widget

    def _set_accel_scroll(self, enabled: bool):
        self.config.set_stats_accel_scroll(enabled)
        self._update_accel_scroll_buttons()

    def _update_accel_scroll_buttons(self):
        enabled = self.config.get_stats_accel_scroll()
        for state, btn in self._accel_scroll_buttons.items():
            btn.setProperty("selected", "true" if (state == "On") == enabled else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def _set_show_tassel(self, enabled: bool):
        self.config.set_show_tassel(enabled)
        self._update_show_tassel_buttons()
        if hasattr(self, '_tassel'):
            self._tassel.set_show_tassel(enabled)

    def _update_show_tassel_buttons(self):
        enabled = self.config.get_show_tassel()
        for state, btn in self._show_tassel_buttons.items():
            btn.setProperty("selected", "true" if (state == "On") == enabled else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def _set_default_timeline_view(self, state: str):
        # Persists the default only; does NOT switch the live view (takes effect
        # on the next Timeline tab open).
        self.config.set_default_timeline_view("streak" if state == "Streak" else "heatmap")
        self._update_timeline_view_buttons()

    def _update_timeline_view_buttons(self):
        cur = "Streak" if self.config.get_default_timeline_view() == "streak" else "Heatmap"
        for state, btn in self._timeline_view_buttons.items():
            btn.setProperty("selected", "true" if state == cur else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def _on_tag_changed(self):
        if hasattr(self, '_tag_manager'):
            self._tag_manager.refresh()
        bdp = getattr(getattr(self, '_panel_manager', None), 'book_detail_panel', None)
        if bdp and bdp.isVisible():
            bdp._rebuild_tag_chips()

    def covers_opaquely(self) -> bool:
        """True when the visible tab paints an OPAQUE background, so nothing
        behind this panel can show through.

        Only the Timeline tab does: `QWidget#stats_time_tab { background:
        bg_main }` in themes.py overrides the blanket `QTabWidget QWidget {
        background: transparent }` that every other tab uses. That is a
        deliberate design requirement, not an oversight — the hourly heatmap
        encodes minutes-listened as cell ALPHA (dimmer = fewer minutes), so any
        texture or imagery showing through would corrupt the reading. Do not
        "fix" it by making this tab transparent.

        Read by TransportBarBlurOverlay to skip grab+blur work whose result
        cannot be seen (measured 2026-07-27: ~15 grabs/sec at ~4.4ms each,
        entirely under this opaque tab, delaying the tassel's 33ms sway timer to
        an effective 22.8fps and visibly slowing its swing).
        """
        current = self.tabs.currentWidget() if getattr(self, 'tabs', None) else None
        return current is not None and current.objectName() == "stats_time_tab"

    def _build_time_tab(self) -> QWidget:
        widget = QWidget()
        widget.setObjectName("stats_time_tab")
        widget.setAttribute(Qt.WA_StyledBackground, True)
        outer = QVBoxLayout(widget)
        outer.setContentsMargins(8, 8, 8, 8)
        outer.setSpacing(0)

        self._heatmap = HourlyHeatmap()
        self._heatmap.set_accent_color(self._accent_color)
        outer.addWidget(self._heatmap, 0, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)

        self._streak_grid = StreakGrid()
        self._streak_grid.set_accent_color(self._accent_color)
        outer.addWidget(self._streak_grid, 0, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        outer.addStretch()

        # Which view opens by default (persisted); the tassel toggles transiently.
        self._show_streak_grid = (self.config.get_default_timeline_view() == "streak")
        self._heatmap.setVisible(not self._show_streak_grid)
        self._streak_grid.setVisible(self._show_streak_grid)

        # Tassel overlay — absolutely positioned, mostly tucked under the tab bar.
        self._tassel = TasselOverlay(widget)
        self._tassel.set_colors(self._tassel_body_color)
        self._tassel.set_tassel_colors(
            self._tassel_cord_color, self._tassel_head_color, self._tassel_fringe_color)
        self._tassel.move(2, TasselOverlay.REST_Y)
        self._update_tassel_icon()
        self._tassel.clicked.connect(self._on_tassel_clicked)
        self._tassel.raise_()
        self._tassel.set_show_tassel(self.config.get_show_tassel())
        return widget

    def _update_tassel_icon(self):
        # Showing streak -> clock icon (click goes to heatmap);
        # showing heatmap -> calendar icon (click goes to streak).
        name = "clock.svg" if self._show_streak_grid else "fire.svg"
        self._tassel.set_icon(load_currentcolor_icon(name, self._tassel_icon_color.name(), 14))

    def _on_tassel_clicked(self):
        # Ignore repeat clicks until the bookmark is fully back at rest —
        # without this, _switch_timeline_view() fired on every click regardless
        # of whether the bookmark animation itself was busy (play() no-ops on
        # repeat but this caller didn't check), so rapid clicking queued up
        # multiple overlapping conceal/reveal cycles racing over the same grid
        # visibility state and could hang the view indefinitely.
        if self._tassel.is_busy:
            return
        # Bookmark animation only; transition fires immediately below. The icon
        # updates only once the bookmark is fully retreated (invisible at rest),
        # so it's always showing the *next* destination when next clicked.
        self._tassel.play(None, on_retreated=self._update_tassel_icon)
        self._switch_timeline_view()

    def _switch_timeline_view(self):
        # Phase 1: drain the current grid AND cascade its labels out, simultaneously.
        # The seam (visibility flip) fires only when BOTH complete (2-counter), so it's
        # correct regardless of which finishes first. Phase 2: reveal + labels-in on the
        # incoming grid. One visibility flip, continuous transition.
        going_to_streak = not self._show_streak_grid
        current = self._streak_grid if self._show_streak_grid else self._heatmap

        pending = {"n": 2}

        def _seam():
            pending["n"] -= 1
            if pending["n"] != 0:
                return
            current.setVisible(False)
            self._show_streak_grid = going_to_streak
            nxt = self._streak_grid if going_to_streak else self._heatmap
            nxt.set_label_progress(0.0)   # PRIME: incoming labels hidden so labels-in sweeps them on
            nxt.setVisible(True)
            # Tassel icon updates separately, once it's fully retreated (see
            # _on_tassel_clicked) — not here, to avoid an icon swap mid-animation.
            # Arm labels-in and reveal BEFORE _refresh_time(): set_data -> update() would
            # otherwise paint one frame at _label_progress=0.0 (hidden labels). Both arm
            # calls schedule an update; Qt coalesces them in the same event-loop turn.
            nxt.animate_labels_in()
            nxt.animate_reveal()          # explicit construct wave — set_data does NOT self-reveal
            self._refresh_time(streak_mode="full")   # populates the incoming grid
            self._tassel.raise_()

        current.animate_conceal(on_done=_seam)
        current.animate_labels_out(on_done=_seam)

    def _build_daily_tab(self) -> QWidget:
        widget = QWidget()
        outer = QVBoxLayout(widget)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Header
        header = QWidget()
        header.setObjectName("stats_daily_header")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(8, 6, 8, 6)

        self._day_prev_btn = QPushButton("‹")
        self._day_prev_btn.setObjectName("stats_nav_btn")
        self._day_prev_btn.setFixedWidth(28)
        self._day_prev_btn.clicked.connect(self._day_prev)
        self._day_prev_btn.mousePressEvent = lambda e: (
            self._day_oldest() if e.button() == Qt.MouseButton.RightButton
            else QPushButton.mousePressEvent(self._day_prev_btn, e)
        )

        self._day_label = QLabel("—")
        self._day_label.setObjectName("stats_day_label")
        self._day_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._day_next_btn = QPushButton("›")
        self._day_next_btn.setObjectName("stats_nav_btn")
        self._day_next_btn.setFixedWidth(28)
        self._day_next_btn.clicked.connect(self._day_next)
        self._day_next_btn.mousePressEvent = lambda e: (
            self._day_newest() if e.button() == Qt.MouseButton.RightButton
            else QPushButton.mousePressEvent(self._day_next_btn, e)
        )

        header_layout.addWidget(self._day_prev_btn)
        header_layout.addWidget(self._day_label, stretch=1)
        header_layout.addWidget(self._day_next_btn)

        def _day_wheel(e):
            days = getattr(self, '_active_days', None) or []
            n = len(days)
            if self.config.get_stats_accel_scroll():
                step = 1 if n <= 30 else 2 if n <= 100 else 3 if n <= 200 else 4 if n <= 300 else 7
            else:
                step = 1
            delta = -step if e.angleDelta().y() > 0 else step
            self._current_day_index = max(0, min(n - 1, self._current_day_index + delta))
            self._refresh_daily()
        header.wheelEvent = _day_wheel

        outer.addWidget(header)

        # Total time for the day (restored to top position)
        self._day_total_label = QLabel("")
        self._day_total_label.setObjectName("stats_day_total")
        self._day_total_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        outer.addWidget(self._day_total_label)

        # Scrollable book rows — StatsRowModel/StatsRowDelegate/StatsRowListView.
        # As of 2026-08-09, Week and Month both use this same pair too
        # (_build_weekly_tab/_build_monthly_tab), completing the migration
        # across all three tabs. A real QListView has its own viewport/
        # scrollbar and native indexAt hit-testing, so neither
        # ScrollHoverTracker (the old stale-:hover-on-scroll workaround) nor
        # _claim_container_input (the old flush-sibling-widget boundary-pixel
        # Qt bug workaround) has anything to attach to here — both were
        # removed once Month migrated, the last tab that needed them.
        # No theme dict is available yet at panel-construction time (StatsPanel
        # doesn't store one — theming arrives later via on_theme_changed(theme),
        # same as _accent_color's own "#9B59B6" placeholder default above).
        # The delegate's real colors land on the first on_theme_changed call,
        # exactly like every other themed widget in this panel.
        self._day_model = StatsRowModel(self)
        self._day_delegate = StatsRowDelegate({}, self._placeholder_color, self)
        self._day_list_view = StatsRowListView()
        self._day_list_view.setObjectName("stats_scroll_area")
        self._day_list_view.setModel(self._day_model)
        self._day_list_view.setItemDelegate(self._day_delegate)
        scrollbar_jump.register_snap(
            self._day_list_view.verticalScrollBar(),
            _make_stats_snap(self._day_list_view),
        )
        self._day_list_view.row_clicked.connect(self._on_book_row_clicked)
        # Cover-load-on-miss: mirrors BookDayRow's per-row dispatch, but the
        # completion write-back targets the model (dataChanged) instead of a
        # widget repaint. See _ensure_covers_loaded (called from _refresh_daily)
        # and _dispatch_cover_load/_on_cover_loaded for the shared (not
        # per-tab) dispatch/dedup mechanism.
        self._day_scroll = self._day_list_view  # _cap_rows_viewport/_fixup_scroll_policy read this name

        # A hand-rolled wheelEvent snap-to-row-height handler used to live here
        # (assigned as an instance attribute: `self._day_list_view.wheelEvent =
        # ...`). Removed for two independent, both-confirmed-live reasons:
        # (1) instance-attribute assignment doesn't hook Qt's C++ virtual
        # dispatch reliably in every delivery path — QApplication.sendEvent
        # targeting the outer view widget never reached it at all (only
        # viewport()-targeted events did); (2) even when reached, its math
        # was wrong for this view's actual scroll units — it divided/
        # multiplied bar.value()/bar.maximum() by _STATS_ROW_HEIGHT (52) as
        # if they were pixels, but ScrollPerItem mode (the default, in force
        # before the ScrollPerPixel change above) reports those in ITEM-COUNT
        # units. With 9 rows and bar.maximum()==2, `(2 // 52) * 52 == 0`
        # clamped every wheel scroll straight back to the top. Native
        # QListView wheel handling under ScrollPerPixel (set above) already
        # scrolls correctly and matches Week/Month's QScrollArea feel — no
        # replacement handler is needed.

        outer.addWidget(self._day_list_view, stretch=1)

        self._day_finished_section = QWidget()
        self._day_finished_section.setObjectName("stats_finished_section")
        finished_outer = QVBoxLayout(self._day_finished_section)
        finished_outer.setContentsMargins(4, 4, 4, 4)
        finished_outer.setSpacing(4)

        finished_header = QLabel("Finished today")
        finished_header.setObjectName("settings_header")
        finished_outer.addWidget(finished_header)

        self._day_finished_scroll = FinishedScrollRow(self._assets_dir)
        finished_outer.addWidget(self._day_finished_scroll)

        # Absorbs whatever the capped rows viewport no longer takes, so the
        # slack lands BELOW the rows instead of being redistributed around the
        # block. See _cap_rows_viewport for why the cap needs this to exist.
        outer.addStretch()

        outer.addWidget(self._day_finished_section)
        self._day_finished_section.hide()

        return widget

    def _day_prev(self):
        if self._current_day_index < len(self._active_days) - 1:
            self._current_day_index += 1
            self._refresh_daily()

    def _day_next(self):
        if self._current_day_index > 0:
            self._current_day_index -= 1
            self._refresh_daily()

    def _day_oldest(self):
        if self._active_days:
            self._current_day_index = len(self._active_days) - 1
            self._refresh_daily()

    def _day_newest(self):
        if self._active_days:
            self._current_day_index = 0
            self._refresh_daily()

    def _day_fixup_scroll_policy(self) -> None:
        self._delegate_fixup_scroll_policy('_day')

    def _week_fixup_scroll_policy(self) -> None:
        self._delegate_fixup_scroll_policy('_week')

    def _month_fixup_scroll_policy(self) -> None:
        self._delegate_fixup_scroll_policy('_month')

    def _delegate_fixup_scroll_policy(self, prefix: str) -> None:
        """QListView equivalent of _fixup_scroll_policy, shared by any tab
        using StatsRowModel/StatsRowListView (Day, then Week and Month as of
        2026-08-09 — was `_day_fixup_scroll_policy`, generalized by prefix rather than
        duplicated when Week adopted the same model/view pair).

        Same purpose, same QSS-property mechanism (policy stays
        ScrollBarAlwaysOn always; only the handle's inert/enabled state
        toggles) — but QListView has no .widget()/.sizeHint()-of-content the
        way QScrollArea does. Content height for a uniform-item-size list is
        simply rowCount() * ROW_HEIGHT, which is the direct QListView
        equivalent of what _fixup_scroll_policy reads off the QScrollArea's
        content widget. The cap/addStretch mechanism itself (_cap_rows_viewport,
        the outer layout) is untouched — only this one height computation
        differs from the QScrollArea version, per the design doc's §4 flag
        that this pairing needed explicit re-verification against the live
        app for a QListView, not an assumption that it carries over unchanged.
        """
        view = getattr(self, f'{prefix}_list_view')
        model = getattr(self, f'{prefix}_model')
        content_h = model.rowCount() * _STATS_ROW_HEIGHT
        overflow = content_h - view.viewport().height()
        bar = view.verticalScrollBar()
        needs_bar = overflow >= _STATS_ROW_HEIGHT
        if bar.property("inert") == (not needs_bar):
            return
        bar.setProperty("inert", not needs_bar)
        bar.setEnabled(needs_bar)
        bar.style().unpolish(bar)
        bar.style().polish(bar)

    # Tallest the rows viewport may grow to when there is no Finished section
    # below it: exactly 7 rows. Uncapped, the scroll area absorbs the whole
    # leftover column height, which clears 7 rows plus part of an eighth -- the
    # partial row at the viewport's bottom edge is what renders clipped. It
    # scrolls fine; it is only ever cut at the edge.
    #
    # With a Finished section present the section already consumes the
    # remainder and the viewport lands on a clean 6 rows, verified live at 18
    # rows scrolled top/middle/bottom. That state is left uncapped and alone.
    _ROWS_VIEWPORT_MAX_ROWS_NO_FINISHED = 7

    def _cap_rows_viewport(self, scroll, finished_visible):
        """Cap the rows viewport at a whole number of rows.

        Only works PAIRED with the outer layout's trailing addStretch(), added
        between the scroll area and the Finished section. The scroll area was
        the column's only stretch participant, so constraining its height at
        all -- setFixedHeight AND setMaximumHeight, both tried and both
        reverted -- left the leftover pixels with nowhere to go, and the layout
        redistributed them around the block, pushing the total label and short
        lists down from the top. The stretch gives that slack an explicit home
        below the rows, which is where it belongs visually.

        A stretch never demands space, it only absorbs what is left over, so
        the exactly-full case (6 rows + Finished section) is unaffected: there
        is no slack, the stretch contributes 0px, and that layout stays as it
        is today.
        """
        if finished_visible:
            scroll.setMaximumHeight(16777215)  # QWIDGETSIZE_MAX -- uncapped
        else:
            scroll.setMaximumHeight(
                self._ROWS_VIEWPORT_MAX_ROWS_NO_FINISHED * _STATS_ROW_HEIGHT)

    # `_claim_container_input` (the flush-stacked-widget boundary-pixel hit-
    # testing workaround) was removed 2026-08-09 once Month migrated off
    # BookDayRow-widgets-in-a-QVBoxLayout, the last tab that needed it — see
    # git history for the full implementation if this Qt platform gotcha
    # resurfaces for some future flush-stacked custom-widget list: the last
    # pixel of a flush-stacked widget is not delivered to that widget under
    # real input (proven via tools/row_hittest_minimal.py), only to its
    # parent container, and no offscreen/synthesized-press test can catch it
    # because synthesized presses at the same pixel always land correctly.
    # A real QListView/QAbstractItemView (what Day/Week/Month all use now)
    # has no such gap — native indexAt() hit-testing has nothing to fail on
    # a widget boundary since there are no child widgets, only painted rects.

    def _refresh_daily(self):
        if self._cached_active_days is None:
            self._cached_active_days = self.db.get_active_periods(
                'day', self.config.get_day_start_hour(), include_playback_finished=True)
        self._active_days = self._cached_active_days
        if not self._active_days:
            self._day_model.set_rows([])
            self._day_built_period = None
            self._day_built_sig = None
            self._day_label.setText("No activity yet")
            self._day_total_label.setText("")
            self._day_prev_btn.setEnabled(False)
            self._day_next_btn.setEnabled(False)
            self._day_finished_section.hide()
            return

        self._current_day_index = min(self._current_day_index, len(self._active_days) - 1)
        date_str = self._active_days[self._current_day_index]

        # Format date label
        d = date.fromisoformat(date_str)
        self._day_label.setText(f"{d.strftime('%A, %B')} {d.day}")

        # Navigation button state
        self._day_prev_btn.setEnabled(self._current_day_index < len(self._active_days) - 1)
        self._day_next_btn.setEnabled(self._current_day_index > 0)

        day_start = self.config.get_day_start_hour()
        rows = self.db.get_daily_book_breakdown(date_str, day_start)
        rows = self._inject_active_covers([r for r in rows if (r.get("clock_seconds") or 0.0) >= 60])
        finished = self._inject_active_covers(self.db.get_finished_in_period('day', date_str, day_start))

        # Dispatch cover loads BEFORE the rebuild-avoidance guard, unconditionally,
        # not just inside the rebuild branch — gives the async worker's round-trip
        # (measured ~10-20ms live) the earliest possible head start against the
        # paint that follows set_rows below. _ensure_covers_loaded has its own
        # cheap internal guards (_cover_cache hit, _stats_cover_pending dedup), so
        # calling it on every revisit (even when the signature is unchanged and
        # set_rows is about to be skipped) is free for already-warm books and
        # correctly retries any book whose load never completed last time (e.g.
        # app closed mid-load) instead of being silently skipped forever by the
        # rebuild guard. Confirmed live (2026-08-08) this ordering alone doesn't
        # fully close the race — the DB query above only takes ~1.2ms, nowhere
        # near enough of a head start — but it costs nothing extra and removes
        # one structural reason a cold cover could be perpetually skipped.
        self._ensure_covers_loaded(rows)

        # Rebuild-avoidance guard: revisiting the SAME period (tab switch back,
        # prev-then-next, wheel scroll back) with an unchanged content
        # signature skips the model reset entirely. A genuine data change
        # (new/deleted session, re-finish, cover swap, soft-delete flag flip)
        # always changes the signature and still triggers set_rows below.
        # Guard itself is unchanged from before this migration — only what
        # the branches DO changed (was: skip/run the widget-construction
        # loop; now: skip/run set_rows). See _period_rows_signature.
        sig = self._period_rows_signature(rows, finished)
        if date_str == self._day_built_period and sig == self._day_built_sig:
            # Total label/finished-section visibility/cap are cheap functions
            # of the same rows/finished already fetched above, so recompute
            # them unconditionally (see the shared tail below) rather than
            # early-returning — only the model reset is skipped.
            pass
        else:
            self._day_model.set_rows(rows)
            self._day_built_period = date_str
            self._day_built_sig = sig

        total_seconds = sum(row.get("clock_seconds") or 0.0 for row in rows)
        # Blank, not "0m", when the day exists only via a playback finish
        # (no qualifying session rows) — the book shows in the Finished strip.
        self._day_total_label.setText(self._format_duration(total_seconds) if rows else "")

        # set_items has its own internal signature guard (see
        # FinishedScrollRow.set_items) so this stays cheap even when called
        # every refresh.
        self._day_finished_scroll.set_items(finished, self._on_book_row_clicked, self._placeholder_color)
        if finished:
            self._day_finished_section.show()
        else:
            self._day_finished_section.hide()
        # Cap follows the section's visibility — set together so the two can
        # never disagree. See _cap_rows_viewport.
        self._cap_rows_viewport(self._day_scroll, bool(finished))
        # Scheduled AFTER the cap: _day_fixup_scroll_policy measures overflow
        # against the viewport height, so it has to see the capped one or it
        # leaves a live handle on a list that has nothing to scroll.
        QTimer.singleShot(0, self._day_fixup_scroll_policy)

    def _build_weekly_tab(self) -> QWidget:
        widget = QWidget()
        outer = QVBoxLayout(widget)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        header = QWidget()
        header.setObjectName("stats_daily_header")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(8, 6, 8, 6)

        self._week_prev_btn = QPushButton("‹")
        self._week_prev_btn.setObjectName("stats_nav_btn")
        self._week_prev_btn.setFixedWidth(28)
        self._week_prev_btn.clicked.connect(self._week_prev)
        self._week_prev_btn.mousePressEvent = lambda e: (
            self._week_oldest() if e.button() == Qt.MouseButton.RightButton
            else QPushButton.mousePressEvent(self._week_prev_btn, e)
        )

        self._week_label = QLabel("—")
        self._week_label.setObjectName("stats_day_label")
        self._week_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._week_next_btn = QPushButton("›")
        self._week_next_btn.setObjectName("stats_nav_btn")
        self._week_next_btn.setFixedWidth(28)
        self._week_next_btn.clicked.connect(self._week_next)
        self._week_next_btn.mousePressEvent = lambda e: (
            self._week_newest() if e.button() == Qt.MouseButton.RightButton
            else QPushButton.mousePressEvent(self._week_next_btn, e)
        )

        header_layout.addWidget(self._week_prev_btn)
        header_layout.addWidget(self._week_label, stretch=1)
        header_layout.addWidget(self._week_next_btn)

        def _week_wheel(e):
            weeks = getattr(self, '_active_weeks', None) or []
            delta = -1 if e.angleDelta().y() > 0 else 1
            self._current_week_index = max(0, min(len(weeks) - 1, self._current_week_index + delta))
            self._refresh_weekly()
        header.wheelEvent = _week_wheel

        outer.addWidget(header)

        # Total time for the week
        self._week_total_label = QLabel("")
        self._week_total_label.setObjectName("stats_day_total")
        self._week_total_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        outer.addWidget(self._week_total_label)

        self._week_model = StatsRowModel(self)
        self._week_delegate = StatsRowDelegate({}, self._placeholder_color, self)
        self._week_list_view = StatsRowListView()
        self._week_list_view.setObjectName("stats_scroll_area")
        self._week_list_view.setModel(self._week_model)
        self._week_list_view.setItemDelegate(self._week_delegate)
        scrollbar_jump.register_snap(
            self._week_list_view.verticalScrollBar(),
            _make_stats_snap(self._week_list_view),
        )
        self._week_list_view.row_clicked.connect(self._on_book_row_clicked)
        self._week_scroll = self._week_list_view  # _cap_rows_viewport/_fixup_scroll_policy read this name

        outer.addWidget(self._week_list_view, stretch=1)

        self._week_finished_section = QWidget()
        self._week_finished_section.setObjectName("stats_finished_section")
        finished_outer = QVBoxLayout(self._week_finished_section)
        finished_outer.setContentsMargins(4, 4, 4, 4)
        finished_outer.setSpacing(4)

        finished_header = QLabel("Finished this week")
        finished_header.setObjectName("settings_header")
        finished_outer.addWidget(finished_header)

        self._week_finished_scroll = FinishedScrollRow(self._assets_dir)
        finished_outer.addWidget(self._week_finished_scroll)

        outer.addStretch()  # see the day tab — absorbs the capped viewport's slack

        outer.addWidget(self._week_finished_section)
        self._week_finished_section.hide()

        return widget

    def _week_prev(self):
        if self._current_week_index < len(self._active_weeks) - 1:
            self._current_week_index += 1
            self._refresh_weekly()

    def _week_next(self):
        if self._current_week_index > 0:
            self._current_week_index -= 1
            self._refresh_weekly()

    def _week_oldest(self):
        if self._active_weeks:
            self._current_week_index = len(self._active_weeks) - 1
            self._refresh_weekly()

    def _week_newest(self):
        if self._active_weeks:
            self._current_week_index = 0
            self._refresh_weekly()

    def _refresh_weekly(self):
        from datetime import datetime, timedelta
        if self._cached_active_weeks is None:
            self._cached_active_weeks = self.db.get_active_periods(
                'week', self.config.get_day_start_hour(), include_playback_finished=True)
        self._active_weeks = self._cached_active_weeks
        if not self._active_weeks:
            self._week_model.set_rows([])
            self._week_built_period = None
            self._week_built_sig = None
            self._week_label.setText("No activity yet")
            self._week_total_label.setText("")
            self._week_prev_btn.setEnabled(False)
            self._week_next_btn.setEnabled(False)
            self._week_finished_section.hide()
            return

        self._current_week_index = min(self._current_week_index, len(self._active_weeks) - 1)
        week_str = self._active_weeks[self._current_week_index]

        year, week = week_str.split("-W")
        monday = datetime.strptime(f"{year}-W{week}-1", "%Y-W%W-%w").date()
        sunday = monday + timedelta(days=6)
        self._week_label.setText(f"{monday.strftime('%b')} {monday.day} – {sunday.strftime('%b')} {sunday.day}")

        self._week_prev_btn.setEnabled(self._current_week_index < len(self._active_weeks) - 1)
        self._week_next_btn.setEnabled(self._current_week_index > 0)

        day_start = self.config.get_day_start_hour()
        rows = self._inject_active_covers(
            [r for r in self.db.get_books_listened_in_period('week', week_str, day_start)
             if (r.get("clock_seconds") or 0.0) >= 60]
        )
        finished = self._inject_active_covers(self.db.get_finished_in_period('week', week_str, day_start))

        # Dispatch cover loads BEFORE the rebuild-avoidance guard — see
        # _refresh_daily for why (head start against the paint that follows
        # set_rows; also retries any book whose load never completed last
        # time, since this runs even when set_rows itself is about to be
        # skipped below).
        self._ensure_covers_loaded(rows)

        # Rebuild-avoidance guard — see _refresh_daily / _period_rows_signature.
        sig = self._period_rows_signature(rows, finished)
        if week_str == self._week_built_period and sig == self._week_built_sig:
            pass
        else:
            self._week_model.set_rows(rows)
            self._week_built_period = week_str
            self._week_built_sig = sig

        total_seconds = sum(row.get("clock_seconds") or 0.0 for row in rows)
        self._week_total_label.setText(self._format_duration(total_seconds) if rows else "")

        self._week_finished_scroll.set_items(finished, self._on_book_row_clicked, self._placeholder_color)
        if finished:
            self._week_finished_section.show()
        else:
            self._week_finished_section.hide()
        self._cap_rows_viewport(self._week_scroll, bool(finished))
        # Scheduled after the cap — see the day tab.
        QTimer.singleShot(0, self._week_fixup_scroll_policy)

    def _build_monthly_tab(self) -> QWidget:
        widget = QWidget()
        outer = QVBoxLayout(widget)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        header = QWidget()
        header.setObjectName("stats_daily_header")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(8, 6, 8, 6)

        self._month_prev_btn = QPushButton("‹")
        self._month_prev_btn.setObjectName("stats_nav_btn")
        self._month_prev_btn.setFixedWidth(28)
        self._month_prev_btn.clicked.connect(self._month_prev)
        self._month_prev_btn.mousePressEvent = lambda e: (
            self._month_oldest() if e.button() == Qt.MouseButton.RightButton
            else QPushButton.mousePressEvent(self._month_prev_btn, e)
        )

        self._month_label = QLabel("—")
        self._month_label.setObjectName("stats_day_label")
        self._month_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._month_next_btn = QPushButton("›")
        self._month_next_btn.setObjectName("stats_nav_btn")
        self._month_next_btn.setFixedWidth(28)
        self._month_next_btn.clicked.connect(self._month_next)
        self._month_next_btn.mousePressEvent = lambda e: (
            self._month_newest() if e.button() == Qt.MouseButton.RightButton
            else QPushButton.mousePressEvent(self._month_next_btn, e)
        )

        header_layout.addWidget(self._month_prev_btn)
        header_layout.addWidget(self._month_label, stretch=1)
        header_layout.addWidget(self._month_next_btn)

        def _month_wheel(e):
            months = getattr(self, '_active_months', None) or []
            delta = -1 if e.angleDelta().y() > 0 else 1
            self._current_month_index = max(0, min(len(months) - 1, self._current_month_index + delta))
            self._refresh_monthly()
        header.wheelEvent = _month_wheel

        outer.addWidget(header)

        # Total time for the month
        self._month_total_label = QLabel("")
        self._month_total_label.setObjectName("stats_day_total")
        self._month_total_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        outer.addWidget(self._month_total_label)

        self._month_model = StatsRowModel(self)
        self._month_delegate = StatsRowDelegate({}, self._placeholder_color, self)
        self._month_list_view = StatsRowListView()
        self._month_list_view.setObjectName("stats_scroll_area")
        self._month_list_view.setModel(self._month_model)
        self._month_list_view.setItemDelegate(self._month_delegate)
        scrollbar_jump.register_snap(
            self._month_list_view.verticalScrollBar(),
            _make_stats_snap(self._month_list_view),
        )
        self._month_list_view.row_clicked.connect(self._on_book_row_clicked)
        self._month_scroll = self._month_list_view  # _cap_rows_viewport/_fixup_scroll_policy read this name

        outer.addWidget(self._month_list_view, stretch=1)

        self._month_finished_section = QWidget()
        self._month_finished_section.setObjectName("stats_finished_section")
        finished_outer = QVBoxLayout(self._month_finished_section)
        finished_outer.setContentsMargins(4, 4, 4, 4)
        finished_outer.setSpacing(4)

        finished_header = QLabel("Finished this month")
        finished_header.setObjectName("settings_header")
        finished_outer.addWidget(finished_header)

        self._month_finished_scroll = FinishedScrollRow(self._assets_dir)
        finished_outer.addWidget(self._month_finished_scroll)

        outer.addStretch()  # see the day tab — absorbs the capped viewport's slack

        outer.addWidget(self._month_finished_section)
        self._month_finished_section.hide()

        return widget

    def _month_prev(self):
        if self._current_month_index < len(self._active_months) - 1:
            self._current_month_index += 1
            self._refresh_monthly()

    def _month_next(self):
        if self._current_month_index > 0:
            self._current_month_index -= 1
            self._refresh_monthly()

    def _month_oldest(self):
        if self._active_months:
            self._current_month_index = len(self._active_months) - 1
            self._refresh_monthly()

    def _month_newest(self):
        if self._active_months:
            self._current_month_index = 0
            self._refresh_monthly()

    def _refresh_monthly(self):
        from datetime import datetime
        if self._cached_active_months is None:
            self._cached_active_months = self.db.get_active_periods(
                'month', self.config.get_day_start_hour(), include_playback_finished=True)
        self._active_months = self._cached_active_months
        if not self._active_months:
            self._month_model.set_rows([])
            self._month_built_period = None
            self._month_built_sig = None
            self._month_label.setText("No activity yet")
            self._month_total_label.setText("")
            self._month_prev_btn.setEnabled(False)
            self._month_next_btn.setEnabled(False)
            self._month_finished_section.hide()
            return

        self._current_month_index = min(self._current_month_index, len(self._active_months) - 1)
        month_str = self._active_months[self._current_month_index]

        d = datetime.strptime(month_str, "%Y-%m").date()
        self._month_label.setText(d.strftime("%B %Y"))

        self._month_prev_btn.setEnabled(self._current_month_index < len(self._active_months) - 1)
        self._month_next_btn.setEnabled(self._current_month_index > 0)

        day_start = self.config.get_day_start_hour()
        rows = self._inject_active_covers(
            [r for r in self.db.get_books_listened_in_period('month', month_str, day_start)
             if (r.get("clock_seconds") or 0.0) >= 60]
        )
        finished = self._inject_active_covers(self.db.get_finished_in_period('month', month_str, day_start))

        # Dispatch cover loads BEFORE the rebuild-avoidance guard — see
        # _refresh_daily for why.
        self._ensure_covers_loaded(rows)

        # Rebuild-avoidance guard — see _refresh_daily / _period_rows_signature.
        sig = self._period_rows_signature(rows, finished)
        if month_str == self._month_built_period and sig == self._month_built_sig:
            pass
        else:
            self._month_model.set_rows(rows)
            self._month_built_period = month_str
            self._month_built_sig = sig

        total_seconds = sum(row.get("clock_seconds") or 0.0 for row in rows)
        self._month_total_label.setText(self._format_duration(total_seconds) if rows else "")

        self._month_finished_scroll.set_items(finished, self._on_book_row_clicked, self._placeholder_color)
        if finished:
            self._month_finished_section.show()
        else:
            self._month_finished_section.hide()
        self._cap_rows_viewport(self._month_scroll, bool(finished))
        # Scheduled after the cap — see the day tab.
        QTimer.singleShot(0, self._month_fixup_scroll_policy)

    def _on_tab_changed(self, index: int):
        self._invalidate_period_cache()
        # Qt's own QStackedWidget hands real keyboard focus to the newly-current page widget
        # on every tab switch — including a MOUSE click on the tab itself, not just a keyboard
        # Left/Right (which never triggers this: QTabBar.keyPressEvent handles Left/Right
        # natively and keeps focus on the tab bar the whole time — see the _NAV_METHODS comment
        # block below). Every Stats tab page (stats_time_tab et al.) is a plain, NoFocus
        # QWidget, so focus lands there anyway even though nothing can navigate TO or FROM it —
        # QWidget.setFocus() succeeds unconditionally when called directly by Qt internals, it
        # only refuses external focus-chain entry (Tab/click) into a NoFocus widget. Confirmed
        # live 2026-09-08 via [STATS-FOCUS-TRACE]: clicking a tab (not typing) left
        # QApplication.focusWidget() permanently on the page container, and every subsequent
        # arrow press was silently dropped by _handle_stats_arrows (focus matched neither the
        # tab bar nor any button row, so `pos is None` -> return False) with nothing left to
        # recover it except Tab. Reclaiming the tab bar here — unconditionally, since a tab
        # switch is the ONE moment we know for certain no row/spinbox/list-view content inside
        # the new tab has been deliberately focused yet — closes the gap at its source instead
        # of adding a global safety net.
        self.tabs.tabBar().setFocus(Qt.FocusReason.OtherFocusReason)
        # Switching INTO the opaque Timeline tab makes the blurred transport
        # region invisible; switching OUT of it makes it visible again. Tell the
        # overlay so it can drop / rebuild its cached frame instead of either
        # grabbing under an opaque surface or leaving a stale blur behind.
        # See covers_opaquely() for why Timeline alone is opaque.
        pm = getattr(self, '_panel_manager', None)
        blur = getattr(pm, '_transport_bar_blur', None) if pm else None
        if blur is not None:
            if self.covers_opaquely():
                blur.hide_for_panel()
            elif self.isVisible() and self.config.get_blur_enabled():
                # The blur-enabled check is REQUIRED here, not redundant with the
                # one guarding PanelManager._apply_transport_bar_blur. This is a
                # second, independent entry point into show_for_panel, and it used
                # to re-arm the overlay on EVERY tab switch regardless of the
                # Panel background mode — so with Transparent or Opaque selected,
                # switching Stats tabs silently restarted the grab (measured:
                # 132 grabs / 264 panel hide-show cycles in 90s with blur off).
                #
                # That grab hides and re-shows the whole panel ~5x/sec, which is
                # what made Stats row hover drift and blink under a stationary
                # cursor, and it clears only on a Timeline switch (hide_for_panel
                # above) or a panel close — matching the "background isn't blurred
                # but it still behaves as if blur were on, until I switch again"
                # report from the scrollbar-drag session.
                blur.show_for_panel(self)
        if self.tabs.tabText(index) == "Overall":
            self.refresh_overall()
        elif self.tabs.tabText(index) == "Day":
            self._refresh_daily()
        elif self.tabs.tabText(index) == "Week":
            self._refresh_weekly()
        elif self.tabs.tabText(index) == "Month":
            self._refresh_monthly()
        elif self.tabs.tabText(index) == "Timeline":
            QTimer.singleShot(0, lambda: self._refresh_time(streak_mode="full"))
            grid = self._streak_grid if getattr(self, "_show_streak_grid", False) else self._heatmap
            grid.set_label_progress(1.0)   # labels shown statically on a plain tab open (no sweep)
            grid.animate_reveal()
            self._tassel.raise_()
        elif self.tabs.tabText(index) == "⚙":
            if hasattr(self, '_tag_manager'):
                self._tag_manager.refresh()

    # ── Day/Week/Month keyboard nav ───────────────────────────────────────────
    # CORRECTED 2026-09-08: this docstring previously said StatsPanel itself is granted real
    # Qt focus on open because it "isn't in panel_tab_widgets" — that stopped being true the
    # same day, once Stats joined the tab-bar-navigable panel set (see
    # PanelManager._start_stats_entry's panel_key="stats" and panel_tab_widgets("stats")).
    # Initial focus now lands on the Stats tab bar, not the panel root.
    #
    # This override still only fires as a QWidget.keyPressEvent bubble-up — i.e. only when a
    # focused CHILD widget doesn't consume Left/Right itself and Qt's normal propagation walks
    # it up to StatsPanel. Confirmed still safe for the new tab-bar-focused case: QTabBar's own
    # native keyPressEvent consumes Left/Right to switch tabs (see panels.py's
    # _ThemesTabBarInterceptor docstring — "keyboard — Left/Right, handled natively by
    # QTabBar.keyPressEvent"), so it never propagates up to here while the tab bar holds focus.
    # This method therefore still only ever fires for the case it was built for: focus resting
    # somewhere INSIDE a Day/Week/Month tab (currently nothing does, since those tabs have no
    # keyboard-focusable content yet — Day/Week/Month's own row-list keyboard nav is a later,
    # separate pass) with no more specific widget claiming the key first.
    _NAV_METHODS = {
        "Day":   ("_day_prev", "_day_next"),
        "Week":  ("_week_prev", "_week_next"),
        "Month": ("_month_prev", "_month_next"),
    }

    def keyPressEvent(self, event: QKeyEvent):
        key = event.key()
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            pair = self._NAV_METHODS.get(self.tabs.tabText(self.tabs.currentIndex()))
            if pair is not None:
                prev_name, next_name = pair
                getattr(self, prev_name if key == Qt.Key.Key_Left else next_name)()
                return
        super().keyPressEvent(event)

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(5, 5, 5, 5)

        self.tabs = QTabWidget()
        self.tabs.setObjectName("stats_tabs")

        self.tabs.addTab(self._build_overall_tab(), "Overall")
        self.tabs.insertTab(1, self._build_time_tab(), "Timeline") # Insert Hour tab at index 1
        self.tabs.addTab(self._build_daily_tab(), "Day")
        self.tabs.addTab(self._build_weekly_tab(), "Week")
        self.tabs.addTab(self._build_monthly_tab(), "Month")
        #self.tabs.addTab(self._build_options_tab(), "⚙️")
        self.tabs.addTab(self._build_options_tab(), "⚙")

        self.tabs.currentChanged.connect(self._on_tab_changed)

        layout.addWidget(self.tabs)
        self.refresh_overall()

    def _on_bar_date_clicked(self, date_str: str):
    # Find the date in active_days and set index
        self._active_days = self.db.get_active_periods(
            'day', self.config.get_day_start_hour(), include_playback_finished=True)
        if date_str in self._active_days:
            self._current_day_index = self._active_days.index(date_str)
        else:
            self._current_day_index = 0
        # Switch to Daily tab
        for i in range(self.tabs.count()):
            if self.tabs.tabText(i) == "Day":
                self.tabs.setCurrentIndex(i)
                break
    # _on_tab_changed fires automatically, which calls _refresh_daily

    def showEvent(self, event):
        super().showEvent(event)
        QApplication.instance().installEventFilter(self)

    def hideEvent(self, event):
        QApplication.instance().removeEventFilter(self)
        super().hideEvent(event)

    def eventFilter(self, obj, event):
        # OCCLUSION GUARD (2026-09-25, added while tracing a Book Detail open-cost investigation
        # — not a live-reported correctness bug like the same-shaped Tags fix this mirrors, see
        # TagManagerWidget.eventFilter's own OCCLUSION GUARD comment for the reference case).
        # This is a QApplication-wide filter, installed in showEvent and removed only in
        # hideEvent — and Book Detail occludes (raises above) rather than hides Stats, so this
        # filter stays fully installed and fully live for the whole time Book Detail is open on
        # top of it, taxing every single Qt event anywhere in the app for no benefit (the whole
        # filter exists only to dismiss the "Reset all stats" confirmation on a stray key/click,
        # and neither can legitimately reach Stats' widgets while Book Detail covers them and
        # holds real Qt focus). Checked before deciding this was safe to add (not assumed): the
        # confirmation this filter dismisses already has an independent hard-timeout QTimer
        # (_on_reset_stats, 7000ms singleShot -> _cancel_reset_stats) that fires regardless of
        # this filter, so silencing the filter while occluded cannot strand the confirmation
        # permanently — at worst it stays visibly armed up to 7s longer than it would have with
        # a legitimate dismiss input, which was never reachable while occluded anyway. Same
        # shape as the Tags fix: check whether something is genuinely on top FIRST, decline
        # (return False) if so, rather than trusting isVisible() alone.
        bdp = getattr(getattr(self, '_panel_manager', None), 'book_detail_panel', None)
        if bdp is not None and bdp.isVisible():
            return False
        # ANY key other than Space/Enter/Return while "Reset all stats" is armed must cancel
        # JUST the confirmation (and swallow that press — pure dismiss, not also whatever the
        # key would otherwise do), not fall through to MainWindow._handle_tab_escape ->
        # PanelManager.escape_active_panel() -> _close_stats_flow() (would close the whole
        # panel), and not fall through to _handle_stats_arrows' Delete branch either (which,
        # before this fix, unconditionally called reset_btn.click() again — RE-ARMING/
        # restarting the 7s timer instead of dismissing, live-reported 2026-09-09 as part of
        # the same "confirmations need to behave consistently" ask that produced this rule).
        # Originally only checked Key_Escape; generalized 2026-09-09 to match Tags'
        # delete-tag confirm (tag_manager.py's _handle_tag_detail_keys), the one pre-existing
        # site in this app that already swallows-and-dismisses on any non-confirm key — see
        # that method's own comment for why swallowing (not also performing the key's normal
        # action) was the live design call, app-wide, for this exact situation. Checked BEFORE
        # the existing click-outside branch below (both cancel the same confirm; order between
        # them doesn't matter).
        if (event.type() == QEvent.Type.KeyPress
                and event.key() not in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter)
                and self._reset_confirm_label.isVisible()):
            self._cancel_reset_stats()
            return True
        if (
            event.type() == QEvent.Type.MouseButtonPress
            and self._reset_confirm_label.isVisible()
        ):
            gpos = event.globalPosition().toPoint()

            def hits(w):
                return w.isVisible() and QRect(
                    w.mapToGlobal(w.rect().topLeft()),
                    w.mapToGlobal(w.rect().bottomRight())
                ).contains(gpos)

            if not hits(self._reset_confirm_label) and not hits(self._reset_stats_btn):
                self._cancel_reset_stats()
        return super().eventFilter(obj, event)

    def _on_reset_stats(self):
        self._reset_confirm_label.setVisible(True)
        if self._reset_cancel_timer:
            self._reset_cancel_timer.stop()
        self._reset_cancel_timer = QTimer(self)
        self._reset_cancel_timer.setSingleShot(True)
        self._reset_cancel_timer.timeout.connect(self._cancel_reset_stats)
        self._reset_cancel_timer.start(7000)

    def _cancel_reset_stats(self):
        if self._reset_cancel_timer:
            self._reset_cancel_timer.stop()
        self._reset_confirm_label.setVisible(False)

    def _on_reset_stats_confirmed(self):
        self._cancel_reset_stats()
        self.db.reset_stats()
        self.refresh_all()
        bdp = getattr(getattr(self, '_panel_manager', None), 'book_detail_panel', None)
        if bdp and bdp.isVisible():
            bdp._refresh_stats()

    def _on_day_start_hour_changed(self, hour: int):
        """Day boundary changed — every day's attribution shifts, so fully
        rebuild the streak grid cache (clear then build) and re-stamp the cache
        date. Cheap (<=364 rows). hour comes from the signal, not config, so this
        is independent of slot connection order."""
        from datetime import timedelta
        self.db.reset_streak_grid_cache()
        self.db.build_streak_grid_cache(hour)
        today_adjusted = datetime.now() - timedelta(hours=hour)
        self.config.set_streak_grid_cache_date(today_adjusted.strftime('%Y-%m-%d'))
        self._arm_streak_rollover_timer()

    def _arm_streak_rollover_timer(self):
        """Schedules a single-shot rebuild for the exact instant the adjusted
        streak-grid day next rolls over, so a long-running session doesn't need
        a relaunch to pick up "today" once day_start_hour's boundary passes.
        Zero idle polling — this fires exactly once per real day boundary, then
        reschedules itself. Also re-armed by _on_day_start_hour_changed whenever
        the setting changes, so a pending shot always matches the current hour."""
        if self._streak_rollover_timer is not None:
            self._streak_rollover_timer.stop()
        hour = self.config.get_day_start_hour()
        next_rollover = _next_streak_rollover(hour)
        ms = max(1000, int((next_rollover - datetime.now()).total_seconds() * 1000))
        self._streak_rollover_timer = QTimer(self)
        self._streak_rollover_timer.setSingleShot(True)
        self._streak_rollover_timer.timeout.connect(self._on_streak_rollover)
        self._streak_rollover_timer.start(ms)

    def _on_streak_rollover(self):
        """Fires once at the adjusted-day boundary. Not a reset+rebuild like
        _on_day_start_hour_changed — a rollover doesn't change historical
        attribution, it only needs to extend the cached window forward and
        flip newly-qualifying cells, which build_streak_grid_cache already does
        idempotently without a prior clear."""
        from datetime import timedelta
        hour = self.config.get_day_start_hour()
        self.db.build_streak_grid_cache(hour)
        today_adjusted = datetime.now() - timedelta(hours=hour)
        self.config.set_streak_grid_cache_date(today_adjusted.strftime('%Y-%m-%d'))
        if self.isVisible():
            self.refresh_current_tab()
        self._arm_streak_rollover_timer()

    def _refresh_time(self, streak_mode: str = "none"):
        """streak_mode:
        "full"     - the grid cells/labels are also animating (tab click,
                     view-switch seam). Full 0->previous->[pause]->current
                     count-up.
        "catch_up" - plain panel slide-reopen, Timeline already the active
                     tab (so _on_tab_changed never fires this session). Grid
                     cells/labels stay static per the no-animate-on-reopen
                     rule, but the streak number alone still needs to call
                     out an increment that happened while the panel was
                     closed: snaps to previous, pauses, ticks to current.
        "none"     - plain panel slide-reopen onto a tab other than Timeline,
                     or any other refresh with no streak transition to show.
                     set_data() snaps the number straight to current."""
        if getattr(self, "_show_streak_grid", False):
            from datetime import timedelta
            day_start = self.config.get_day_start_hour()
            cache = self.db.get_streak_grid_cache()
            streak = self.db.get_streaks(day_start)
            finished = self.db.get_streak_grid_finished_dates(day_start)
            # Anchor the grid's "today" cell on the day_start_hour-adjusted date
            # (same shift as the cache rows and get_streaks), not the midnight
            # calendar date — else a post-midnight session lands one cell off.
            adjusted_today = (datetime.now() - timedelta(hours=day_start)).date()
            self._streak_grid.set_data(cache, streak, finished, adjusted_today)
            if streak_mode in ("full", "catch_up"):
                # Persisted across app restarts — see Config.get/set_last_shown_streak.
                # Written immediately after the call: both animate_streak_count() and
                # catch_up_streak_count() read it synchronously before any animation
                # actually plays, so persisting now (not after the animation finishes)
                # correctly marks "shown" for next time regardless of session length.
                prev_shown = self.config.get_last_shown_streak()
                current_val = int(streak.get('current', 0))
                if streak_mode == "full":
                    self._streak_grid.animate_streak_count(previous=prev_shown)
                else:
                    self._streak_grid.catch_up_streak_count(prev_shown)
                self.config.set_last_shown_streak(current_val)
        else:
            rows = self.db.get_hourly_heatmap(n_days=14)
            self._heatmap.set_data(rows, datetime.now().date())

    def _invalidate_period_cache(self):
        self._cached_active_days = None
        self._cached_active_weeks = None
        self._cached_active_months = None

    def refresh_all(self):
        self._invalidate_period_cache()
        self.refresh_overall()
        self._refresh_daily()
        self._refresh_weekly()
        self._refresh_monthly()
        self._refresh_time()

    def refresh_current_tab(self):
        self._invalidate_period_cache()
        name = self.tabs.tabText(self.tabs.currentIndex())
        if name == "Overall":
            self.refresh_overall()
        elif name == "Day":
            self._refresh_daily()
        elif name == "Week":
            self._refresh_weekly()
        elif name == "Month":
            self._refresh_monthly()
        elif name == "Timeline":
            # Panel slide-reopen with Timeline already active: currentChanged
            # never fires (the tab index didn't change), so this is the only
            # refresh — grid cells/labels stay static (no animate_reveal /
            # animate_labels_in call here), but the streak number still needs
            # to call out any increment that happened while the panel was
            # closed. See _refresh_time's streak_mode docstring.
            self._refresh_time(streak_mode="catch_up")

    def suspend_timeline_paint(self) -> None:
        """Stops the currently-visible Timeline grid (`_streak_grid` or `_heatmap`) from
        repainting for the duration of the Stats panel's own slide, added 2026-09-25 after
        live instrumentation (`_wire_paint_probe`, generalized the same night to cover Stats'
        own slide, not just Book Detail's — see NOTES.md) found `StreakGrid.paintEvent` costing
        20-27ms per call and firing 6-12 times during a single ~300ms Stats slide — the grid's
        content is already fully determined by `refresh_current_tab()`/`_refresh_time()`, which
        run BEFORE `.show()`/the slide starts (see `_start_stats_entry`, panels.py), so nothing
        legitimate changes what either grid paints between slide-start and slide-finish.

        FIRST VERSION WAS WRONG, corrected same night, live-reported by Pryme with screenshots:
        a bare `setUpdatesEnabled(False)` with no proxy made the grid slide in visibly BLANK,
        then pop fully-painted the instant `resume_timeline_paint()` ran — because disabling
        updates doesn't skip repainting unchanged content, it skips ALL painting, including the
        grid's very first paint if it hadn't painted yet by the time it became visible (which it
        hadn't — `_start_stats_entry` calls this before `.show()`). The original reasoning
        ("neither grid moves, so no proxy is needed") addressed the wrong risk — a proxy isn't
        needed to track MOTION here (correct, unlike Book Detail's own
        `_wire_slide_paint_suppression`, panels.py, where the panel's own `pos` IS the animated
        property), but IS needed to show the grid's ALREADY-CORRECT content immediately instead
        of nothing. Now: grabs a pixmap of the grid BEFORE disabling its updates, shows that
        pixmap via a plain `QLabel` proxy (`self._timeline_paint_proxy`, built lazily, parented
        to the grid's own parent so it shares the same coordinate space, positioned at the
        grid's exact `.geometry()`, raised above it) for the whole suspended window. The proxy
        needs no position tracking (see above — nothing here moves relative to its parent).

        Only suspends whichever grid `_show_streak_grid` says is actually visible — the hidden
        one already has `setVisible(False)` and gets no paint events regardless, so suspending
        it too would be a no-op, not a second real saving. Call `resume_timeline_paint()` at
        slide-finish; do not leave a grid suspended indefinitely, or a genuine external content
        change (day-start-hour rollover, a book finished while the panel is open) would silently
        fail to repaint until the next full show/hide cycle."""
        grid = self._streak_grid if getattr(self, "_show_streak_grid", False) else self._heatmap
        if not hasattr(self, "_timeline_paint_proxy"):
            self._timeline_paint_proxy = QLabel(grid.parentWidget())
            self._timeline_paint_proxy.hide()
        proxy = self._timeline_paint_proxy
        proxy.setPixmap(grid.grab())
        proxy.setGeometry(grid.geometry())
        proxy.raise_()
        proxy.show()
        grid.setUpdatesEnabled(False)

    def resume_timeline_paint(self) -> None:
        """Pairs with suspend_timeline_paint() — re-enables the same grid's updates, forces one
        real repaint so it reflects its current (unchanged, per suspend's own docstring) content
        rather than staying visually stale until something else happens to trigger a repaint,
        then hides the proxy (the grid's own live paint takes over from here)."""
        grid = self._streak_grid if getattr(self, "_show_streak_grid", False) else self._heatmap
        grid.setUpdatesEnabled(True)
        grid.update()
        if hasattr(self, "_timeline_paint_proxy"):
            self._timeline_paint_proxy.hide()

    def _inject_active_covers(self, rows: list[dict]) -> list[dict]:
        for row in rows:
            bp = row.get("book_path")
            if bp:
                row["active_cover_path"] = self.db.get_active_cover_path(bp)
        return rows

    @staticmethod
    def _period_rows_signature(rows: list[dict], finished: list[dict]) -> tuple:
        """Order-sensitive identity signature for a Day/Week/Month period's
        full rendered content: the filtered+cover-injected book rows AND the
        Finished-strip rows. Covers everything BookDayRow/FinishedBookThumb
        actually read at draw time — book_id alone (or even just row COUNT)
        misses changes that alter what's rendered without changing which
        books are present: a new session against an already-listed book
        shifting clock_seconds/position deltas, a re-finish flipping
        is_finished, a cover swap, or a soft-delete flag (is_deleted/
        is_excluded/is_missing) flipping on resurrection/exclusion. Same
        reasoning FinishedScrollRow.set_items already documents for its own
        _current_sig — mirrored here rather than reinvented.

        Deliberately NOT keyed on session_count/"last modified" alone: two
        different sessions against the same book on the same day can net out
        to the same displayed totals, and that's fine to treat as unchanged
        (nothing on screen would differ) — but any real DB write always
        changes the affected book's clock_seconds/position fields, which stays
        wrapped in this signature.
        """
        row_sig = tuple(
            (r.get("book_id"), r.get("clock_seconds"), r.get("book_seconds_advanced"),
             r.get("furthest_position"), r.get("period_position_start"),
             r.get("period_position_end"), r.get("is_finished"),
             r.get("active_cover_path") or r.get("cover_path"),
             r.get("is_deleted"), r.get("is_excluded"), r.get("is_missing"),
             r.get("book_title"), r.get("book_author"), r.get("book_duration"))
            for r in rows
        )
        finished_sig = tuple(
            (r.get("book_id"), r.get("event_time"),
             r.get("active_cover_path") or r.get("cover_path"),
             r.get("is_deleted"), r.get("is_excluded"), r.get("is_missing"))
            for r in finished
        )
        return (row_sig, finished_sig)

    def on_cover_changed(self, book_path: str, cover_path: str) -> None:
        current_tab = self.tabs.tabText(self.tabs.currentIndex())
        tab_finished = {
            "Overall": [self._finished_scroll_row],
            "Day": [self._day_finished_scroll],
            "Week": [self._week_finished_scroll],
            "Month": [self._month_finished_scroll],
        }
        for scroll_row in tab_finished.get(current_tab, []):
            for widget in self._iter_finished_thumbs(scroll_row):
                if widget._row_data.get("book_path") == book_path:
                    widget.refresh_cover(cover_path)
        # Day/Week/Month cover refresh: all three now go through
        # _delegate_refresh_cover_for_path, unconditionally (not gated on
        # current_tab) so even a hidden tab's model gets its _cover_cache
        # entry corrected. Replaces the old per-widget BookDayRow.refresh_cover
        # loop (via _iter_day_rows, removed 2026-08-09 once Month migrated —
        # the last tab still building BookDayRow widgets in a QVBoxLayout).
        for prefix in self._STATS_DELEGATE_PREFIXES:
            if hasattr(self, f'{prefix}_model'):
                self._delegate_refresh_cover_for_path(prefix, book_path, cover_path)

    def on_cover_reloaded(self, book_id: int, book_path: str) -> None:
        """The Library replaced this book's picture in the shared _cover_cache in place (its
        cover changed on disk): repaint it here from the cache, with no placeholder in
        between (unlike on_cover_changed, which evicts and loads)."""
        pixmap = COVERS.any_size(book_id)
        if pixmap is None or pixmap.isNull():
            return
        for prefix in self._STATS_DELEGATE_PREFIXES:
            delegate = getattr(self, f'{prefix}_delegate', None)
            if delegate is not None:
                delegate.invalidate_cover(book_id)
            model = getattr(self, f'{prefix}_model', None)
            if model is None:
                continue
            idx = model.index_for_book_id(book_id)
            if idx.isValid():
                model.dataChanged.emit(idx, idx)
        for name in ('_finished_scroll_row', '_day_finished_scroll', '_week_finished_scroll',
                     '_month_finished_scroll'):
            scroll_row = getattr(self, name, None)
            if scroll_row is None:
                continue
            for widget in self._iter_finished_thumbs(scroll_row):
                if widget._row_data.get("book_id") == book_id:
                    widget._apply_cover(pixmap)

    _STATS_DELEGATE_PREFIXES = ('_day', '_week', '_month')

    def _delegate_refresh_cover_for_path(self, prefix: str, book_path: str, cover_path: str) -> None:
        """BookDayRow.refresh_cover equivalent, retargeted at a StatsRowModel
        instead of a widget repaint — same _cover_cache evict + CoverLoaderWorker
        dispatch, dataChanged instead of setPixmap. `prefix` is '_day', '_week',
        or '_month' — selects which tab's model/delegate/view this touches
        (`{prefix}_model`, `{prefix}_delegate`, `{prefix}_list_view`), so all
        three tabs share this one method instead of duplicating a per-tab
        copy — generalized 2026-08-09 as Week and then Month adopted the same
        StatsRowModel/StatsRowDelegate pair Day already used.
        Dispatch dedup/worker-retention (`_stats_cover_pending`/
        `_day_active_workers`) is shared across ALL prefixes, not per-tab —
        see _dispatch_cover_load's docstring for why."""
        model = getattr(self, f'{prefix}_model')
        for row in model._rows:
            if row.get("book_path") != book_path:
                continue
            book_id = row.get("book_id")
            if not book_id:
                continue
            if book_id in _cover_cache:
                del _cover_cache[book_id]
            delegate = getattr(self, f'{prefix}_delegate', None)
            if delegate is not None:
                delegate.invalidate_cover(book_id)
            row["active_cover_path"] = cover_path
            if cover_path and os.path.exists(cover_path):
                self._dispatch_cover_load(book_id, book_path, cover_path, cover_path)
            else:
                idx = model.index_for_book_id(book_id)
                if idx.isValid():
                    model.dataChanged.emit(idx, idx)
            list_view = getattr(self, f'{prefix}_list_view', None)
            if list_view is not None:
                list_view.viewport().update()

    def _dispatch_cover_load(self, book_id, book_path: str, cover_path, active_cover_path) -> None:
        """Raw-mode CoverLoaderWorker dispatch, identical to BookDayRow's own
        (duck-typed book_data object, cover_loaded signal, QThreadPool) — the
        only mechanical change is that completion writes to _cover_cache and
        emits dataChanged on every tab's model that has this book_id, instead
        of calling setPixmap on a per-row QLabel. Not touching
        _sized_cover_cache/LANCZOS — out of scope per the design doc.

        Dedup (`_stats_cover_pending`) is keyed on book_id ALONE, shared across
        every tab (Day/Week/eventually Month), not per-prefix — a book's cover
        is the same file regardless of which tab is asking for it, so two tabs
        requesting the same never-yet-cached book_id at the same time must
        share one in-flight CoverLoaderWorker, not race two redundant ones.
        Same reasoning for the worker-retention set (`_day_active_workers`,
        name kept from when Day was the only caller — it has never been
        Day-specific in behavior, a plain set works the same for any caller's
        workers)."""
        if not hasattr(self, '_stats_cover_pending'):
            self._stats_cover_pending: set = set()
        if book_id in self._stats_cover_pending:
            return
        self._stats_cover_pending.add(book_id)
        worker = CoverLoaderWorker(
            type('_SD', (), {'path': book_path, 'cover_path': cover_path, 'id': book_id})(),
            active_cover_path=active_cover_path,
        )
        worker.signals.cover_loaded.connect(
            self._on_cover_loaded, Qt.ConnectionType.QueuedConnection
        )
        # Keep a strong Python reference until finished — QThreadPool.start()
        # is documented to take ownership at the C++/Qt level, but the local
        # `worker`/`worker.signals` objects are otherwise free for shiboken to
        # garbage-collect the instant this method returns, before the pooled
        # thread ever calls run(). LibraryPanel's own preloader dispatch
        # (_active_workers, library.py) already does this defensively; the
        # Day-tab dispatch never did. Confirmed live (2026-08-08) as the real
        # cause of the flicker bug: without this set, a cover load dispatched
        # from a plain nav-click flow (not a manual re-trigger) never
        # completed at all — QThreadPool.activeThreadCount() stayed 0 for 5+
        # seconds and the completion callback never fired, leaving the row
        # permanently on the placeholder until some other event (a later
        # rebuild, cache warm from the Library preloader, etc.) eventually
        # supplied a real cover — which is what read as a "flicker" rather
        # than a simple, expected one-time cold-cache pop-in.
        if not hasattr(self, '_day_active_workers'):
            self._day_active_workers = set()
        self._day_active_workers.add(worker)
        worker.signals.finished.connect(
            lambda w=worker: self._day_active_workers.discard(w),
            Qt.ConnectionType.QueuedConnection
        )
        QThreadPool.globalInstance().start(worker)

    def _on_cover_loaded(self, book_id: int, image: QImage) -> None:
        self._stats_cover_pending.discard(book_id)
        if image.isNull():
            return
        _cover_cache[book_id] = QPixmap.fromImage(image)
        # Notify EVERY tab currently holding this book_id, not just whichever
        # tab happened to trigger the dispatch — a book can legitimately
        # appear in both Day and Week's row lists at once (e.g. today's day
        # is inside the currently-viewed week), and both need the repaint.
        for prefix in self._STATS_DELEGATE_PREFIXES:
            delegate = getattr(self, f'{prefix}_delegate', None)
            if delegate is not None:
                delegate.invalidate_cover(book_id)
            model = getattr(self, f'{prefix}_model', None)
            if model is None:
                continue
            idx = model.index_for_book_id(book_id)
            if idx.isValid():
                model.dataChanged.emit(idx, idx)
                list_view = getattr(self, f'{prefix}_list_view', None)
                if list_view is not None:
                    list_view.viewport().update()

    def _eager_warm_stats_history_covers(self) -> None:
        """Fire once, at StatsPanel construction (app startup, before the user
        has ever opened Stats) — dispatches a background query for every book
        Stats history can ever show, then warms _cover_cache for all of them.

        This is the fix for the genuine timing-gap flash on active books
        (confirmed live 2026-08-08 via trace: Shroud/A Drop of Corruption both
        still hit a real cache miss even after moving _day_ensure_covers_loaded
        earlier in _refresh_daily — that reorder alone can't beat the async
        round-trip because there's no lead time between a book's FIRST dispatch
        and the paint that immediately follows it). Dispatching for the WHOLE
        70-book history set at construction time, instead of only the currently
        displayed period, gives every book a multi-second-or-more head start —
        by the time a user opens Stats and navigates to any given day, its
        cover has had the app's whole startup sequence to load, not zero time.

        The DB lookup (get_all_stats_history_books) runs off-thread via
        _StatsHistoryLookupWorker — see that class for why this is safe and
        necessary (measured ~27ms cold, not a cost this pays on the main
        thread). This method only fires the worker and connects its
        completion; the actual per-book cover dispatch happens in
        _on_stats_history_lookup_done once the query result is back.

        Uses the active_cover_path get_all_stats_history_books() already
        resolves via a single joined query, not book.cover_path alone — an
        earlier version of this method used the scanner thumbnail only, on
        the theory that resolving the active cover was too expensive to do
        for all 70 books. That was wrong: this whole lookup runs off the main
        thread already, so the extra query cost doesn't matter here the way
        it would on the UI thread, and — the real bug — a book warmed with the
        WRONG pixmap (scanner thumbnail instead of its custom active cover)
        was never corrected by a later visit as assumed, because
        _day_ensure_covers_loaded's own `if book_id in _cover_cache: continue`
        guard has no way to distinguish "warm with the right cover" from
        "warm with the wrong one" — it just sees an entry and skips. Found and
        fixed 2026-08-08 after a live check showed a custom-cover book
        displaying its embedded cover in the Day tab. See
        get_all_stats_history_books()'s own docstring for the query detail."""
        worker = _StatsHistoryLookupWorker(self.db)
        if not hasattr(self, '_day_active_workers'):
            self._day_active_workers = set()
        self._day_active_workers.add(worker)

        def _on_finished(books, w=worker):
            # _StatsHistoryLookupWorker.finished carries the result (list[Book]),
            # unlike CoverLoaderWorker's plain no-arg `finished` signal elsewhere
            # in this file — a lambda relying on a `w=worker` DEFAULT to dodge
            # the emitted argument breaks here, because Qt binds the emitted
            # `books` list to the lambda's first positional parameter regardless
            # of any default, silently landing the list into `w` instead of the
            # worker (confirmed live 2026-08-08: `TypeError: unhashable type:
            # 'list'` from `_day_active_workers.discard(w)`). Fixed by giving
            # `books` its own real parameter name so `w` is never in the
            # collision path.
            self._day_active_workers.discard(w)
            self._on_stats_history_lookup_done(books)

        worker.finished.connect(_on_finished, Qt.ConnectionType.QueuedConnection)
        QThreadPool.globalInstance().start(worker)

    def _on_stats_history_lookup_done(self, results: list) -> None:
        for book, active_cover_path in results:
            book_id = getattr(book, 'id', None)
            book_path = getattr(book, 'path', None)
            cover_path = getattr(book, 'cover_path', None)
            load_path = active_cover_path or cover_path
            if not (book_id and book_path and load_path and os.path.exists(load_path)):
                continue
            if COVERS.any_size(book_id) is not None:
                continue
            self._dispatch_cover_load(book_id, book_path, cover_path, active_cover_path)

    def _ids_in_lists(self) -> list:
        """Books in the Day, Week and Month lists. The memory limit must not drop their covers:
        they are asked for only when a list is rebuilt, by _ensure_covers_loaded."""
        return [row.get("book_id") for prefix in self._STATS_DELEGATE_PREFIXES
                for row in getattr(getattr(self, f'{prefix}_model', None), '_rows', ())]

    def _ensure_covers_loaded(self, rows: list[dict]) -> None:
        """Dispatch a raw CoverLoaderWorker for every row not already in
        _cover_cache — called once after set_rows() rebuilds a StatsRowModel
        (Day, Week, or Month), mirroring what BookDayRow.__init__ used to do
        per-row at construction time. Shared across tabs (renamed from
        `_day_ensure_covers_loaded` 2026-08-09 when Week, then Month, adopted
        the same model/delegate pair) — nothing here reads which tab called
        it, since _dispatch_cover_load's own dedup is keyed on book_id alone."""
        for row in rows:
            book_id = row.get("book_id")
            book_path = row.get("book_path")
            cover_path = row.get("cover_path")
            active_cover_path = row.get("active_cover_path")
            load_path = active_cover_path or cover_path
            if not (book_id and book_path and load_path and os.path.exists(load_path)):
                continue
            if COVERS.any_size(book_id) is not None:
                continue
            self._dispatch_cover_load(book_id, book_path, cover_path, active_cover_path)


    def _iter_finished_thumbs(self, scroll_row):
        layout = scroll_row._layout
        for i in range(layout.count()):
            item = layout.itemAt(i)
            if item and item.widget() and isinstance(item.widget(), FinishedBookThumb):
                yield item.widget()

    def set_panel_manager(self, panel_manager):
        self._panel_manager = panel_manager

    def _on_book_row_clicked(self, row_data: dict):
        if hasattr(self, '_panel_manager'):
            self._panel_manager.open_book_detail(row_data, tab='stats')