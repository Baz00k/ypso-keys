"""A small, flat visual theme for the wizard.

Qt Widgets stays the toolkit; this only adds spacing, a readable type scale and a few
accent colours so the app does not look like a raw dialog. Colours come from one
palette and read on the default light background. Status labels carry a dynamic
``state`` property (ready / notready / busy / failed) that this stylesheet colours.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QComboBox, QWidget

ACCENT = "#2457d6"
ACCENT_HOVER = "#1d49b8"
OK = "#1a7f37"
WARN = "#8a6d00"
BAD = "#b42318"
TEXT = "#1b1f24"
MUTED = "#5b6570"
BORDER = "#d6dbe1"
SURFACE = "#ffffff"
CANVAS = "#f3f5f8"

STYLESHEET = f"""
* {{
    font-size: 14px;
    color: {TEXT};
}}
QMainWindow, QWidget#page {{
    background: {CANVAS};
}}
QStackedWidget {{
    background: {CANVAS};
}}
QLabel#pageHeading {{
    font-size: 22px;
    font-weight: 600;
    padding-bottom: 2px;
}}
QLabel#pageSubtitle {{
    color: {MUTED};
    padding-bottom: 4px;
}}
QLabel#sectionLabel {{
    color: {MUTED};
    font-size: 12px;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 1px;
}}
QWidget#card {{
    background: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 10px;
}}
QFrame#navBar {{
    border-top: 1px solid {BORDER};
}}
QPushButton {{
    background: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 7px;
    padding: 7px 16px;
    min-height: 18px;
}}
QPushButton:hover {{ border-color: {ACCENT}; }}
QPushButton:disabled {{ color: {MUTED}; background: {CANVAS}; border-color: {BORDER}; }}
QPushButton#primary, QPushButton#nextButton, QPushButton#startButton,
QPushButton#installButton, QPushButton#removeButton {{
    background: {ACCENT};
    border: 1px solid {ACCENT};
    color: #ffffff;
    font-weight: 600;
}}
QPushButton#primary:hover, QPushButton#nextButton:hover, QPushButton#startButton:hover,
QPushButton#installButton:hover, QPushButton#removeButton:hover {{
    background: {ACCENT_HOVER};
    border-color: {ACCENT_HOVER};
}}
QPushButton#primary:disabled, QPushButton#nextButton:disabled, QPushButton#startButton:disabled,
QPushButton#installButton:disabled, QPushButton#removeButton:disabled {{
    background: #a9bcf0;
    border-color: #a9bcf0;
    color: #ffffff;
}}
QComboBox, QLineEdit {{
    background: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 7px;
    padding: 6px 10px;
    min-height: 18px;
}}
QComboBox {{
    combobox-popup: 0;
    padding-right: 30px;
}}
QComboBox::drop-down {{
    subcontrol-origin: border;
    subcontrol-position: top right;
    width: 28px;
    border: none;
    border-top-right-radius: 7px;
    border-bottom-right-radius: 7px;
    background: transparent;
}}
QComboBox QAbstractItemView {{
    background: {SURFACE};
    border: 1px solid {BORDER};
    padding: 4px;
    outline: 0;
    selection-background-color: #e5ecfb;
    selection-color: {TEXT};
}}
QComboBox QAbstractItemView::item {{
    padding: 6px 8px;
    min-height: 20px;
}}
QComboBox:focus, QLineEdit:focus {{ border-color: {ACCENT}; }}
QLabel#statusChip {{
    border-radius: 11px;
    padding: 3px 12px;
    font-weight: 600;
    background: {CANVAS};
    color: {MUTED};
}}
QLabel#statusChip[state="ready"] {{ background: #e4f3e8; color: {OK}; }}
QLabel#statusChip[state="notready"] {{ background: #fbf0d6; color: {WARN}; }}
QLabel#statusChip[state="busy"] {{ background: #e5ecfb; color: {ACCENT}; }}
QLabel#statusChip[state="failed"] {{ background: #fbe4e2; color: {BAD}; }}
QLabel#errorLabel {{ color: {BAD}; }}
QLabel#stepsLabel {{ color: {MUTED}; }}
QProgressBar {{
    border: 1px solid {BORDER};
    border-radius: 7px;
    background: {SURFACE};
    min-height: 20px;
    text-align: center;
}}
QProgressBar::chunk {{
    background: {ACCENT};
    border-radius: 6px;
}}
QToolButton#advancedButton {{
    border: none;
    color: {MUTED};
    padding: 4px 0;
}}
"""


class FlatComboBox(QComboBox):
    """QComboBox with a flat, antialiased chevron instead of Fusion's beveled drop-down."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)

    def showPopup(self) -> None:
        view = self.view()
        if view is not None:
            view.updateGeometry()
            view.setMinimumWidth(self.width())
        super().showPopup()

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = QColor(MUTED if self.isEnabled() else BORDER)
        pen = QPen(color, 1.6)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        cx = self.width() - 15.0
        cy = self.height() / 2.0
        painter.drawPolyline(
            [
                QPointF(cx - 4.0, cy - 2.0),
                QPointF(cx, cy + 2.5),
                QPointF(cx + 4.0, cy - 2.0),
            ]
        )
        painter.end()
