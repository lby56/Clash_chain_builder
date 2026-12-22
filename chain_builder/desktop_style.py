"""Local, high-DPI vector artwork and styles for the desktop window."""
from __future__ import annotations

from PySide6.QtCore import Qt, QPointF, QRectF
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QComboBox, QSpinBox, QWidget

PATHS = {
    "link": "M10 13a5 5 0 0 0 7 .1l3-3a5 5 0 0 0-7-7l-2 2 M14 11a5 5 0 0 0-7-.1l-3 3a5 5 0 0 0 7 7l2-2",
    "desktop": "M3 4h18v13H3z M12 17v4 M8 21h8",
    "relay": "M3 4h18v6H3z M3 14h18v6H3z M6 7h1 M6 17h1",
    "shield": "M12 2l8 3v6q0 7-8 11-8-4-8-11V5z M8.5 11.5l2.5 2.5 4.5-5",
    "gear": "M4 6h5m4 0h7M4 12h10m4 0h2M4 18h2m4 0h10 M9 4h4v4H9z M14 10h4v4h-4z M6 16h4v4H6z",
    "folder": "M3 19V5h6l2 2h10v3M3 19l3-9h16l-3 9z",
    "speed": "M4 18a10 10 0 1 1 16 0H4z M12 14l5-6 M12 14h.2",
    "export": "M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5",
    "eye": "M2 12Q12-3 22 12 12 27 2 12z M9 12a3 3 0 1 0 6 0 3 3 0 1 0-6 0",
    "hidden": "M3 3l18 18 M3 10l-1 2q5 7 12 6 M8 6q8-2 14 6l-3 4",
    "search": "M3 10a7 7 0 1 0 14 0 7 7 0 1 0-14 0 M15 15l6 6",
    "check": "M4 12l5 5L20 6",
    "file": "M5 2h9l5 5v15H5z M14 2v6h5 M9 12h6m-6 4h6",
    "nodes": "M9 3h6v5H9z M3 16h6v5H3z M15 16h6v5h-6z M12 8v4 M6 16v-4h12v4",
}


def icon(key, color="#466075", size=18, tile=False):
    pix = QPixmap(size * 2, size * 2)
    pix.fill(Qt.transparent)
    bg = '<rect width="24" height="24" rx="6" fill="#087F79"/>' if tile else ""
    transform = 'transform="translate(3,3) scale(.75)"' if tile else ""
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">{bg}'
           f'<path {transform} d="{PATHS[key]}" fill="none" stroke="{color}" '
           'stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round"/></svg>')
    painter = QPainter(pix)
    QSvgRenderer(svg.encode()).render(painter)
    painter.end()
    pix.setDevicePixelRatio(2)
    return QIcon(pix)


def _chevron(widget, y, direction):
    p = QPainter(widget)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor("#5b7285"), 1.6))
    x = widget.width() - 14
    p.drawLine(x-4, y-direction*2, x, y+direction*2)
    p.drawLine(x, y+direction*2, x+4, y-direction*2)
    p.end()


class Choice(QComboBox):
    def paintEvent(self, event):
        super().paintEvent(event)
        _chevron(self, self.height() // 2, 1)


class Amount(QSpinBox):
    def paintEvent(self, event):
        super().paintEvent(event)
        _chevron(self, self.height() // 2 - 6, -1)
        _chevron(self, self.height() // 2 + 6, 1)


class Route(QWidget):
    """Diagram of the configured route, independent of the running client."""
    def __init__(self):
        super().__init__()
        self.setFixedHeight(98)
        self.setAccessibleName("拟生成的链式代理路径")
        self.steps = []
        self.images = [icon(key, "#84f3db", 23) for key in ("desktop", "relay", "shield")]

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w = self.width()
        bg = QLinearGradient(0, 0, w, 98)
        bg.setColorAt(0, QColor("#162d47"))
        bg.setColorAt(1, QColor("#0c474b"))
        p.setBrush(bg)
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(QRectF(self.rect()), 14, 14)
        for x in range(w - 175, w - 10, 13):
            for y in range(10, 93, 13):
                p.setBrush(QColor(163, 255, 239, 11 + (x + 175 - w) // 7))
                p.drawEllipse(QPointF(x, y), 1.1, 1.1)
        anchors = [26, int(w * .36), int(w * .705)]
        for i, (caption, name) in enumerate(self.steps):
            x = anchors[i]
            next_x = anchors[i + 1] if i < 2 else w
            p.setBrush(QColor(100, 243, 211, 24))
            p.setPen(QPen(QColor(100, 243, 211, 70), 1))
            p.drawEllipse(QPointF(x + 21, 49), 21, 21)
            self.images[i].paint(p, x + 10, 38, 22, 22)
            f = self.font()
            f.setPixelSize(12)
            p.setFont(f)
            p.setPen(QColor("#a0c7d3"))
            p.drawText(x + 56, 41, caption)
            f.setPixelSize(17)
            f.setBold(True)
            p.setFont(f)
            p.setPen(QColor("#ffffff"))
            label = p.fontMetrics().elidedText(name, Qt.ElideRight, next_x - x - (124 if i < 2 else 72))
            p.drawText(x + 56, 67, label)
            if i < 2:
                start = x + 56 + max(119, p.fontMetrics().horizontalAdvance(label)) + 12
                end = next_x - 16
                p.setPen(QPen(QColor("#60969d"), 1.25))
                for dy in (-11, 0, 11):
                    path = QPainterPath(QPointF(start, 49))
                    path.cubicTo(start + 24, 49 + dy * 1.4, end - 24, 49 + dy * 1.4, end, 49)
                    p.drawPath(path)
                p.setBrush(QColor("#79e8d2"))
                p.setPen(Qt.NoPen)
                p.drawEllipse(QPointF((start + end) / 2, 49), 3, 3)
        p.end()


STYLE = """
QWidget { color: #203349; font-size: 14px; }
QMainWindow, QDialog, QWidget#base, QScrollArea { background: #f1f5f9; border: none; }
QLabel { background: transparent; }
QFrame#bar, QFrame#footer { background: white; }
QFrame#bar { border-bottom: 1px solid #dfe7ee; }
QFrame#footer { border-top: 1px solid #dfe7ee; }
QFrame#card { background: white; border: 1px solid #dbe5ed; border-radius: 13px; }
QLabel#brand { font-size:19px; font-weight:700; color:#142f45; }
QLabel#heading { font-size:17px; font-weight:700; color:#152e43; }
QLabel#muted, QLabel#status { color:#586e82; font-size:13px; }
QLabel#field { font-size:13px; font-weight:600; color:#3b5065; }
QLabel#badge { font-size:12px; font-weight:600; color:#08796e; background:#e2f6f0; border-radius:10px; padding:4px 10px; }
QLabel#warning { font-size:13px; color:#ab4719; }
QLineEdit, QSpinBox, QComboBox {
    background:#fbfcfe; border:1px solid #cdd9e4; border-radius:7px;
    padding:5px 10px; min-height:24px; selection-background-color:#077b74; selection-color:white;
}
QComboBox { padding-right:12px; }
QComboBox::drop-down { border:none; width:24px; }
QComboBox::down-arrow, QSpinBox::up-arrow, QSpinBox::down-arrow { image:none; }
QSpinBox::up-button, QSpinBox::down-button { width:25px; border:none; }
QScrollBar:vertical { width:10px; background:#f0f4f7; }
QScrollBar::handle:vertical { background:#beced9; min-height:22px; border-radius:5px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height:0; }
QComboBox QAbstractItemView { background:white; border:1px solid #cfdae5; selection-background-color:#ddf5f0; selection-color:#086057; }
QComboBox QAbstractItemView::item { min-height:31px; }
QLineEdit:focus, QSpinBox:focus, QComboBox:focus { border:1px solid #07988a; background:white; }
QComboBox:disabled, QLineEdit:disabled, QSpinBox:disabled { color:#8291a4; background:#f2f5f8; }
QPushButton { border-radius:7px; border:1px solid #cbd9e4; padding:5px 13px; min-height:24px; font-weight:600; background:white; }
QPushButton:hover { background:#eef9f7; border-color:#62b8ac; color:#00695f; }
QPushButton:pressed { background:#d9f3ef; }
QPushButton:focus { border-color:#088f86; }
QPushButton#primary { background:#087f79; border:1px solid #087f79; color:#fff; }
QPushButton#primary:hover { background:#066961; }
QPushButton#minor { background:#e4f6f2; border-color:#d3eee7; color:#076e67; }
QPushButton#minor:hover { background:#c7f1e7; }
QPushButton#link { background:transparent; border:none; color:#087970; padding:4px; font-size:13px; }
QPushButton#link:hover { background:#eff9f7; }
QPushButton:disabled, QPushButton#primary:disabled, QPushButton#minor:disabled { background:#ebf0f5; border-color:#e3e9f1; color:#8192a3; }
QTableWidget { background:white; border:1px solid #e1e8ef; border-radius:7px; gridline-color:transparent; outline:none; }
QHeaderView::section { background:#f2f6fa; color:#4d6578; border:none; padding:8px; font-size:13px; font-weight:600; }
QTableWidget::item { padding:2px 8px; }
QTableWidget::item:hover { background:#eef8f7; }
QCheckBox { spacing:7px; font-size:13px; }
QProgressBar { background:#deeceb; border:0; border-radius:2px; }
QProgressBar::chunk { background:#078a7b; border-radius:2px; }
QToolTip { background:#193449; color:white; padding:6px; border:none; }
"""
