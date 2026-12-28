"""Opt-in live desktop smoke. Use in an isolated Debian 13 build or installed tree."""
import os
import tempfile
import time

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QPushButton

from nebryx_gui.app import Window


def wait(window):
    limit = time.monotonic() + 95
    while window.jobs.job and time.monotonic() < limit:
        QTest.qWait(20)
    assert not window.jobs.job, window.current
    QTest.qWait(100)
    assert not window.notice.isVisible(), [lbl.text() for lbl in window.notice.findChildren(QLabel)]


def main():
    if os.geteuid() == 0:
        raise SystemExit("Run the desktop smoke as a regular user.")
    with tempfile.TemporaryDirectory() as home:
        os.environ.update(XDG_CONFIG_HOME=home, XDG_STATE_HOME=home)
        app = QApplication([])
        window = Window()
        window.resize(1024, 640)
        window.show()
        wait(window)
        assert not window.windowIcon().pixmap(32).isNull()
        assert window.system
        print(app.platformName(), window.system, flush=True)
        for key in window.nav:
            QTest.mouseClick(window.nav[key], Qt.MouseButton.LeftButton)
            wait(window)
            assert window.current == key
            if key == "packages":
                entry = window.content.findChild(QLineEdit)
                entry.setFocus()
                QTest.keyClicks(entry, "bash")
                installed = next(b for b in window.content.findChildren(QPushButton)
                                 if b.text() == "Установленные")
                QTest.mouseClick(installed, Qt.MouseButton.LeftButton)
                wait(window)
                assert any(item.text() == "bash" for item in window.content.findChildren(QLabel))
            print("ok", key, flush=True)
        old = window.current
        QTest.keyClick(window, Qt.Key.Key_Escape)
        wait(window)
        assert window.current != old
        assert window.close()
        app.processEvents()


if __name__ == "__main__":
    main()
