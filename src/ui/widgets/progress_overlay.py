from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QLabel, QProgressBar, QHBoxLayout
)
from PyQt6.QtCore import pyqtSignal, Qt, QEvent, QPropertyAnimation, QEasingCurve
from PyQt6.QtGui import QPainter, QColor

from .styled_button import GhostButton


class ProgressOverlay(QWidget):
    cancel_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("ProgressOverlay")
        self.hide()
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        outer = QVBoxLayout(self)
        outer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        outer.setContentsMargins(0, 0, 0, 0)

        # Card
        card = QWidget()
        card.setObjectName("ProgressOverlay")
        card.setFixedWidth(360)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(32, 28, 32, 28)
        card_layout.setSpacing(12)
        card_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._title = QLabel("Processing...")
        self._title.setObjectName("ProgressTitle")
        self._title.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._bar = QProgressBar()
        self._bar.setRange(0, 100)
        self._bar.setValue(0)
        self._bar.setTextVisible(False)
        self._bar.setFixedHeight(6)

        self._status = QLabel("")
        self._status.setObjectName("ProgressStatus")
        self._status.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._cancel_btn = GhostButton("Cancel")
        self._cancel_btn.clicked.connect(self._on_cancel_clicked)
        self._cancel_btn.hide()

        card_layout.addWidget(self._title)
        card_layout.addSpacing(4)
        card_layout.addWidget(self._bar)
        card_layout.addWidget(self._status)
        card_layout.addSpacing(4)
        card_layout.addWidget(self._cancel_btn, 0, Qt.AlignmentFlag.AlignCenter)

        outer.addWidget(card, 0, Qt.AlignmentFlag.AlignCenter)

        # Follow the parent's size directly. Relying on the main window's
        # resizeEvent misses splitter drags and settings-panel toggles.
        if parent is not None:
            parent.installEventFilter(self)

    def eventFilter(self, obj, event):
        if obj is self.parentWidget() and event.type() == QEvent.Type.Resize:
            self.setGeometry(obj.rect())
        return super().eventFilter(obj, event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor(10, 10, 20, 200))
        super().paintEvent(event)

    def show_operation(self, title: str, cancellable: bool = False):
        self._title.setText(title)
        self._bar.setValue(0)
        self._status.setText("")
        self._cancel_btn.setVisible(cancellable)
        self._cancel_btn.setEnabled(True)
        if self.parentWidget() is not None:
            self.setGeometry(self.parentWidget().rect())
        self.raise_()
        self.show()

    def _on_cancel_clicked(self):
        self._cancel_btn.setEnabled(False)
        self._status.setText("Cancelling…")
        self.cancel_requested.emit()

    def update_progress(self, pct: int, message: str):
        self._bar.setValue(pct)
        self._status.setText(message)

    def hide_operation(self):
        self.hide()
        self._bar.setValue(0)
