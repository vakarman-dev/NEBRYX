"""Small reusable layout primitives for native, accessible Qt controls."""
from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFrame, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton,
    QSizePolicy, QVBoxLayout,
)

from .theme import icon


def box(kind="", *, horizontal=False, pad=0, gap=8):
    frame = QFrame()
    frame.setObjectName(kind)
    layout = QHBoxLayout(frame) if horizontal else QVBoxLayout(frame)
    layout.setContentsMargins(*(pad if isinstance(pad, tuple) else (pad,) * 4))
    layout.setSpacing(gap)
    return frame


def label(text, px=14, tone="", bold=False, wrap=True):
    view = QLabel()
    # Sources and logs are untrusted plain text, never Qt rich text.
    view.setTextFormat(Qt.TextFormat.PlainText)
    view.setText(str(text))
    view.setProperty("px", str(px))
    view.setProperty("tone", tone)
    if bold:
        font = view.font()
        font.setBold(True)
        view.setFont(font)
    if wrap:
        view.setWordWrap(True)
        view.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Minimum)
    return view


def button(text, clicked, kind="", *, name="", art=None):
    control = QPushButton(text)
    control.setObjectName(kind)
    control.setAccessibleName(name or text)
    control.setCursor(Qt.CursorShape.PointingHandCursor)
    control.setAutoDefault(False)
    if art:
        control.setIcon(art)
        control.setIconSize(QSize(20, 20))
    control.clicked.connect(lambda: clicked())
    return control


def combo(title, choices, current=None):
    control = QComboBox()
    control.setAccessibleName(title)
    for value, text in choices:
        control.addItem(text, value)
    index = control.findData(current)
    control.setCurrentIndex(max(0, index))
    return control


def tile(name, theme, mini=False):
    view = label("", wrap=False)
    view.setObjectName("mini" if mini else "tile")
    view.setFixedSize(44, 44)
    view.setAlignment(Qt.AlignmentFlag.AlignCenter)
    view.setPixmap(icon(name, theme).pixmap(QSize(22, 22), view.devicePixelRatioF()))
    return view


def card(theme, symbol, heading, value, detail):
    panel = box("card", pad=18, gap=14)
    panel.setMinimumHeight(146)
    header = box(horizontal=True, gap=12)
    header.layout().addWidget(tile(symbol, theme), 0, Qt.AlignmentFlag.AlignTop)
    body = box(gap=2)
    body.layout().addWidget(label(heading, 14, "muted"))
    body.layout().addWidget(label(value, 23, bold=True))
    header.layout().addWidget(body, 1)
    panel.layout().addWidget(header)
    panel.layout().addStretch()
    panel.layout().addWidget(label(detail, 13, "muted"))
    return panel


def row(theme, symbol, heading, detail="", status="", action=None):
    panel = box("row", horizontal=True, pad=(16, 11, 16, 11), gap=16)
    panel.setMinimumHeight(72)
    layout = panel.layout()
    layout.addWidget(tile(symbol, theme, mini=True))
    content = box(gap=2)
    content.layout().addWidget(label(heading, 17, bold=True))
    if detail:
        content.layout().addWidget(label(detail, 13, "muted"))
    layout.addWidget(content, 3)
    if status:
        layout.addWidget(label(status, 13, "muted"), 1)
    if action:
        layout.addWidget(action)
    return panel


def details(window, title, text, accept="", *, symbol="info"):
    """Read-only, scrollable details or explicit consent. Escape always cancels."""
    dialog = QDialog(window)
    dialog.setWindowTitle(title)
    dialog.resize(min(740, window.width() - 48), min(560, window.height() - 48))
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(22, 22, 22, 22)
    layout.setSpacing(16)
    titlebar = box(horizontal=True, gap=14)
    titlebar.layout().addWidget(tile(symbol, window.theme))
    titlebar.layout().addWidget(label(title, 19, bold=True), 1)
    layout.addWidget(titlebar)
    view = QPlainTextEdit()
    view.setReadOnly(True)
    view.setPlainText(str(text))
    view.setAccessibleName(title)
    layout.addWidget(view, 1)
    footer = box(horizontal=True)
    footer.layout().addStretch()
    close = button(window.tr_text("Отмена", "Cancel") if accept else window.tr_text("Закрыть", "Close"),
                   dialog.reject)
    close.setDefault(True)
    footer.layout().addWidget(close)
    if accept:
        footer.layout().addWidget(button(accept, dialog.accept, "primary"))
    layout.addWidget(footer)
    accepted = dialog.exec() == QDialog.DialogCode.Accepted
    dialog.deleteLater()
    return accepted
