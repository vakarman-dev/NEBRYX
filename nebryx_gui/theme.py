"""The design kit is shared by source, user and system installs."""
import json
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QFontDatabase, QIcon
from PySide6.QtWidgets import QApplication


ASSETS = Path(__file__).resolve().parents[1] / "design/nebryx3/assets"
_FALLBACK = {
    "dark": dict(bg="#151917", sidebar="#1B211D", surface="#242B26", raised="#2D3730",
                 outline="#3D4940", text="#E8EFE8", muted="#A9B8AC", accent="#B2E0B8",
                 onaccent="#183522", soft="#304B37", danger="#FFC0B4", warning="#F1D39B"),
    "light": dict(bg="#F3F7F1", sidebar="#E6EFE5", surface="#FFFFFF", raised="#EEF4EC",
                  outline="#CCD8CD", text="#233129", muted="#53665A", accent="#386B47",
                  onaccent="#FFFFFF", soft="#CDE9CF", danger="#9C382B", warning="#805C16"),
}


def colors():
    try:
        palettes = json.loads((ASSETS / "theme-tokens.json").read_text(encoding="utf-8"))["colors"]
        return {key: defaults | palettes[key] for key, defaults in _FALLBACK.items()}
    except (OSError, ValueError, KeyError, TypeError):
        return _FALLBACK


def theme_name(selected):
    if selected != "system":
        return selected
    scheme = QApplication.styleHints().colorScheme()
    if scheme == Qt.ColorScheme.Unknown:
        return "dark" if QApplication.palette().window().color().lightness() < 128 else "light"
    return "dark" if scheme == Qt.ColorScheme.Dark else "light"


def icon(name, theme="dark"):
    directory = "brand" if name == "nebryx" else f"icons/{theme}"
    path = ASSETS / directory / name
    # Qt packages occasionally omit the SVG plugin. Probe a render as QIcon
    # can be non-null even with an unreadable file.
    vector = QIcon(str(path.with_suffix(".svg")))
    return vector if not vector.pixmap(24, 24).isNull() else QIcon(str(path.with_suffix(".png")))


def apply_theme(window, theme, large):
    family = "Noto Sans" if "Noto Sans" in QFontDatabase.families() else QApplication.font().family()
    font = QFont(family)
    font.setPixelSize(17 if large else 14)
    window.setFont(font)
    size = 1.2 if large else 1.0
    sheet = """
        QMainWindow, QDialog, #page, QScrollArea, QScrollArea > QWidget > QWidget {background: %(bg)s}
        QWidget {color: %(text)s}
        QFrame {border: none}
        #rail, #bar {background: %(sidebar)s}
        #card, #row {background: %(surface)s; border-radius: 18px}
        #row {border-radius: 12px}
        #tile {background: %(soft)s; border-radius: 12px}
        #mini {background: %(raised)s; border-radius: 10px}
        QLabel {background: transparent}
        QLabel[tone=muted] {color: %(muted)s}
        QLabel[tone=danger] {color: %(danger)s}
        QLabel[tone=warning] {color: %(warning)s}
        QLabel[tone=accent] {color: %(accent)s}
        QPushButton, QComboBox, QLineEdit, QSpinBox, QPlainTextEdit {
            background: %(raised)s; border: 2px solid transparent;
            border-radius: 12px; min-height: 24px; padding: 7px 14px;
            selection-background-color: %(accent)s; selection-color: %(onaccent)s
        }
        QComboBox, QSpinBox {padding-right: 30px}
        QComboBox::drop-down {width: 28px; border: 0px}
        QSpinBox::up-button, QSpinBox::down-button {width: 22px; border: 0px; margin-right: 6px}
        QSpinBox::up-button {margin-top: 6px}
        QSpinBox::down-button {margin-bottom: 6px}
        QComboBox QAbstractItemView {
            background: %(raised)s; color: %(text)s; padding: 4px;
            selection-background-color: %(soft)s; selection-color: %(text)s
        }
        QPushButton:hover, QComboBox:hover {background: %(outline)s}
        QPushButton:pressed {background: %(soft)s}
        QPushButton {font-weight: bold}
        QPushButton#primary {background: %(accent)s; color: %(onaccent)s}
        QPushButton#primary:hover {border-color: %(onaccent)s}
        QPushButton#nav, QPushButton#flat {
            background: transparent; padding: 10px 12px; text-align: left; font-weight: normal;
            border-radius: 16px
        }
        QPushButton#nav[compact=true] {text-align: center; padding: 8px}
        QPushButton#nav:hover, QPushButton#flat:hover {background: %(raised)s}
        QPushButton#nav:checked, QPushButton#filter:checked {background: %(soft)s; font-weight: bold}
        QPushButton:disabled {background: %(surface)s; color: %(muted)s}
        QPushButton:focus, QComboBox:focus, QLineEdit:focus, QSpinBox:focus, QPlainTextEdit:focus {
            border-color: %(accent)s
        }
        QPushButton#primary:focus {border: 2px solid %(text)s; background: %(soft)s; color: %(text)s}
        QScrollBar:vertical {width: 10px; background: transparent}
        QScrollBar::handle:vertical {background: %(outline)s; min-height: 28px; border-radius: 5px}
        QScrollBar::handle:vertical:hover {background: %(muted)s}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {height: 0px}
        QToolTip {color: %(text)s; background: %(raised)s; border: 1px solid %(outline)s}
    """ % colors()[theme]
    sheet += f'QPushButton, QComboBox, QSpinBox, QPlainTextEdit, QLineEdit {{font-size: {round(size * 14)}px}}'
    arrow = (ASSETS / "icons" / theme / "chevron.svg").as_posix().replace('"', '\\"')
    sheet += f'QComboBox::down-arrow {{image: url("{arrow}"); width: 16px; height: 16px}}'
    for base in (11, 12, 13, 14, 15, 16, 17, 19, 22, 23, 29):
        sheet += f'QLabel[px="{base}"] {{font-size: {round(base * size)}px}}\n'
    sheet += f'QPushButton#nav {{font-size: {round(size * 16)}px}}'
    window.setStyleSheet(sheet)
