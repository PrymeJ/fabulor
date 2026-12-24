"""Book Detail's file-details notice (review/Plan_261224_locked_field_notice.md, Pryme's design):
shown in place of the tag strip when a book's file tags differ from Pryme's locked values.

Row 1 says which version the header shows; row 2 holds three links whose slots never move or
change width. Each link reacts only over its own text, not its whole slot (the clickable zone
matches the rendered content, CLAUDE.md)."""
from PySide6.QtCore import QEvent, QRect, Qt, Signal
from PySide6.QtGui import QCursor, QFontMetrics
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

NOTICE_HEIGHT = 38          # the tag strip's height: the notice takes its place exactly
ROW_HEIGHT = 17
TEXT_HIDDEN = "The file has other details"
TEXT_SHOWN = "Showing the file's details"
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


class FileNotice(QWidget):
    toggle_clicked = Signal()
    use_clicked = Signal()
    keep_clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("file_notice")
        self.setFixedHeight(NOTICE_HEIGHT)
        v = QVBoxLayout(self)
        # 10 px sides: the header's own inset, so row 1 starts under the cover's left edge.
        v.setContentsMargins(10, 2, 10, 2)
        v.setSpacing(0)
        self.text_label = QLabel(TEXT_HIDDEN)
        self.text_label.setObjectName("file_notice_text")
        self.text_label.setFixedHeight(ROW_HEIGHT)
        v.addWidget(self.text_label)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self.toggle_link = NoticeLink((SHOW_FILE, SHOW_MINE), Qt.AlignmentFlag.AlignLeft)
        self.use_link = NoticeLink((USE_FILE,), Qt.AlignmentFlag.AlignHCenter)
        self.keep_link = NoticeLink((KEEP_MINE,), Qt.AlignmentFlag.AlignRight)
        row.addWidget(self.toggle_link)
        row.addStretch(1)
        row.addWidget(self.use_link)
        row.addStretch(1)
        row.addWidget(self.keep_link)
        v.addLayout(row)
        self.toggle_link.clicked.connect(self.toggle_clicked)
        self.use_link.clicked.connect(self.use_clicked)
        self.keep_link.clicked.connect(self.keep_clicked)

    def set_showing_file(self, shown: bool) -> None:
        self.text_label.setText(TEXT_SHOWN if shown else TEXT_HIDDEN)
        self.toggle_link.setText(SHOW_MINE if shown else SHOW_FILE)
