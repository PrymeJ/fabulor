"""Book Detail's file-details notice (review/Plan_261224_locked_field_notice.md, Pryme's design):
shown in place of the tag strip when a book's file tags differ from Pryme's locked values.

Row 1 says which version the header shows; row 2 holds the "Show file's" / "Show mine" link,
in a slot that never moves or changes width and reacts only over its own text (the clickable
zone matches the rendered content, CLAUDE.md). "Use file's" and "Keep mine" are buttons side by
side on the right, centred over both rows."""
from PySide6.QtCore import QEvent, QRect, Qt, Signal
from PySide6.QtGui import QCursor, QFontMetrics
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

NOTICE_HEIGHT = 38          # the tag strip's height: the notice takes its place exactly
ROW_HEIGHT = 17
BUTTON_HEIGHT = 22
BUTTON_PAD = 8              # each side of a button's text
BUTTON_GAP = 6
TEXT_HIDDEN = "Your edits differ from the file"
TEXT_SHOWN = "This is the file's version"
SHOW_FILE = "Show file's"
SHOW_MINE = "Show mine"
USE_FILE = "Use file's"
KEEP_MINE = "Keep mine"


class NoticeLink(QLabel):
    """A text link in a fixed-width slot, wide enough for every text it can show."""
    clicked = Signal()

    def __init__(self, texts, align, parent=None):
        super().__init__(texts[0], parent)
        self._texts = tuple(texts)
        self.setObjectName("file_notice_link")
        self.setAlignment(align | Qt.AlignmentFlag.AlignVCenter)
        self.setFixedHeight(ROW_HEIGHT)
        self.setMouseTracking(True)
        self._fit()

    def _fit(self):
        fm = QFontMetrics(self.font())
        self.setFixedWidth(max(fm.horizontalAdvance(t) for t in self._texts) + 2)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self._fit()

    def text_rect(self) -> QRect:
        fm = QFontMetrics(self.font())
        w = fm.horizontalAdvance(self.text())
        if self.alignment() & Qt.AlignmentFlag.AlignRight:
            x = self.width() - w
        elif self.alignment() & Qt.AlignmentFlag.AlignHCenter:
            x = (self.width() - w) // 2
        else:
            x = 0
        return QRect(x, 0, w, self.height())

    def setText(self, text):
        super().setText(text)
        # A stationary pointer over the slot: re-read the cursor, the text's width changed.
        self._update_cursor(self.mapFromGlobal(QCursor.pos()))

    def _update_cursor(self, pos):
        if self.rect().contains(pos) and self.text_rect().contains(pos):
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        else:
            self.unsetCursor()

    def mouseMoveEvent(self, event):
        self._update_cursor(event.position().toPoint())
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        self.unsetCursor()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if (event.button() == Qt.MouseButton.LeftButton
                and self.text_rect().contains(event.position().toPoint())):
            event.accept()
            self.clicked.emit()
            return
        super().mousePressEvent(event)


class NoticeButton(QPushButton):
    """A fixed-size button: as wide as its text plus BUTTON_PAD each side, in its own font."""

    def __init__(self, text, parent=None):
        super().__init__(text, parent)
        self.setObjectName("file_notice_btn")
        # Never takes keyboard focus: it hides itself when clicked, and Book Detail's keys
        # belong to the panel (CLAUDE.md, keyboard focus ownership).
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._fit()

    def _fit(self):
        fm = QFontMetrics(self.font())
        self.setFixedSize(fm.horizontalAdvance(self.text()) + 2 * BUTTON_PAD + 2, BUTTON_HEIGHT)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self._fit()


class FileNotice(QWidget):
    toggle_clicked = Signal()
    use_clicked = Signal()
    keep_clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("file_notice")
        self.setFixedHeight(NOTICE_HEIGHT)
        row = QHBoxLayout(self)
        # 10 px sides: the header's own inset, so row 1 starts under the cover's left edge.
        row.setContentsMargins(10, 2, 10, 2)
        row.setSpacing(0)
        rows = QVBoxLayout()
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(0)
        self.text_label = QLabel(TEXT_HIDDEN)
        self.text_label.setObjectName("file_notice_text")
        self.text_label.setFixedHeight(ROW_HEIGHT)
        rows.addWidget(self.text_label)
        self.toggle_link = NoticeLink((SHOW_FILE, SHOW_MINE), Qt.AlignmentFlag.AlignLeft)
        rows.addWidget(self.toggle_link)
        row.addLayout(rows)
        row.addStretch(1)
        self.use_button = NoticeButton(USE_FILE)
        self.keep_button = NoticeButton(KEEP_MINE)
        row.addWidget(self.use_button, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addSpacing(BUTTON_GAP)
        row.addWidget(self.keep_button, 0, Qt.AlignmentFlag.AlignVCenter)
        self.toggle_link.clicked.connect(self.toggle_clicked)
        self.use_button.clicked.connect(self.use_clicked)
        self.keep_button.clicked.connect(self.keep_clicked)

    def set_showing_file(self, shown: bool) -> None:
        self.text_label.setText(TEXT_SHOWN if shown else TEXT_HIDDEN)
        self.toggle_link.setText(SHOW_MINE if shown else SHOW_FILE)
