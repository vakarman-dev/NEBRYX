"""Offscreen front-end regression tests. No real manager or terminal launches."""
import os
import threading
import time
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtWidgets import QApplication, QComboBox, QLabel, QLineEdit, QPushButton
except ModuleNotFoundError:
    QApplication = None

if QApplication:
    from nebryx_cli.models import PackageRef
    from nebryx_gui import app, pages, theme


@unittest.skipUnless(QApplication, "optional PySide6 GUI")
class Desktop(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt = QApplication.instance() or QApplication(["nebryx"])

    def setUp(self):
        self.api = Mock()
        self.api.Cancelled = type("Cancelled", (Exception,), {})
        self.api.settings.return_value = dict(language="en", theme="dark", large_text=False,
                                              sources=["APT", "Flathub"], scope="", history_limit=100)
        self.api.sources.return_value = ["APT", "Flathub"]
        self.api.overview.return_value = dict(os="Test OS", kernel="Kernel", cpu="CPU", gpu="GPU",
                                              memory="32 GiB", storage="8 GiB", last="—")
        self.api.history.return_value = []
        self.api.snapshots.return_value = "Unavailable"
        self.api.devices.return_value = [dict(name="GPU", pci=slot, module="module", status="unknown",
                                              candidate="", origin="") for slot in ("01:00.0", "02:00.0")]
        self.api.diagnostics.return_value = {"check": "unknown"}
        self.api.update_summary.return_value = dict(text="simulated", count=0, size=None, blocked="held")
        for module in (app, pages):
            self.enterContext(patch.object(module, "api", self.api))
        self.window = app.Window()
        self.window.resize(1024, 640)
        self.window.show()
        self.addCleanup(self.window.deleteLater)
        self.addCleanup(self.window.close)
        self.wait()

    def wait(self):
        until = time.monotonic() + 4
        while self.window.jobs.job and time.monotonic() < until:
            self.qt.processEvents()
            time.sleep(.005)
        self.qt.processEvents()
        self.assertIsNone(self.window.jobs.job)

    def labels(self):
        self.qt.processEvents()
        return [label.text() for label in self.window.findChildren(QLabel) if label.isVisible()]

    def click(self, name):
        self.qt.processEvents()
        matches = [button for button in self.window.findChildren(QPushButton)
                   if button.isVisible() and button.accessibleName() == name]
        self.assertTrue(matches, name)
        matches[0].click()
        self.wait()

    def test_assets_and_keyboard(self):
        self.assertEqual(theme.colors(), theme._FALLBACK)
        for scheme in ("dark", "light"):
            for name in pages.PAGES:
                self.assertFalse(theme.icon(name, scheme).pixmap(32).isNull())
        self.window.nav["settings"].setFocus()
        event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier)
        self.qt.sendEvent(self.window, event)
        self.assertEqual(self.window.current, "settings")
        self.window.escape()
        self.assertEqual(self.window.current, "overview")

    def test_pages_and_preferences(self):
        self.assertIn("Test OS", self.labels())
        self.assertFalse(self.window.nav["overview"].text())
        for page in pages.PAGES:
            self.window.nav[page].click()
            self.wait()
            self.assertEqual(self.window.current, page)
            self.assertFalse(self.window.notice.isVisible())
            self.assertIn(pages.PAGES[page][0][1], self.labels())
        options = {c.accessibleName(): c for c in self.window.content.findChildren(QComboBox)}
        for name, value in [("Theme", "light"), ("Language", "ru"), ("Text size", True)]:
            options[name].setCurrentIndex(options[name].findData(value))
        self.click("Save")
        self.api.save_settings.assert_called_once()
        self.assertEqual(self.window.theme, "light")
        self.assertIn("Настройки сохранены", self.labels())

    def test_offline_error_retry_and_cancel_stale_query(self):
        self.api.overview.side_effect = [OSError("offline"), {"os": "Online OS"}]
        self.window.refresh()
        self.wait()
        self.assertIn("offline", self.labels())
        self.click("Retry")
        self.assertIn("Online OS", self.labels())
        finished = threading.Event()
        self.addCleanup(finished.set)
        self.window.read(lambda: finished.wait(2), lambda _: self.fail("stale callback"))
        self.window.escape()
        self.assertIn("Operation cancelled", self.labels())
        finished.set()
        self.qt.processEvents()

    def test_timeout_and_partial_search(self):
        self.window.read(lambda: None, lambda _: self.fail("timed out"))
        self.window.jobs.deadline.timeout.emit()
        self.assertIn("Timed out", self.labels())
        self.window.navigate("packages")
        self.api.search.return_value = [], ["Flathub offline"]
        entry = self.window.content.findChild(QLineEdit)
        entry.setText("test")
        entry.returnPressed.emit()
        self.wait()
        self.api.search.assert_called_once_with("test", "", "")
        self.assertIn("Flathub offline", self.labels())
        self.api.apply.assert_not_called()

    def test_exact_package_plan_decline(self):
        ref = PackageRef("org.foo.App", "App", "Flathub", "--user", origin="flathub")
        self.api.search.return_value = [ref], []
        self.api.info.return_value = ref
        self.api.plan.return_value = "Review"
        self.window.navigate("packages")
        self.window.content.findChild(QLineEdit).setText("App")
        self.click("Search")
        with patch.object(pages, "details", return_value=True), patch.object(app, "details", return_value=False):
            self.click("Details · org.foo.App")
        self.api.plan.assert_called_once_with(["install", "org.foo.App", "--flathub", "--user"])
        self.api.apply.assert_not_called()
        self.assertIn("Operation cancelled", self.labels())

    def test_blocked_update_and_multi_gpu(self):
        self.window.navigate("updates")
        self.wait()
        self.assertIn("held", self.labels())
        self.assertNotIn("Apply", [b.text() for b in self.window.content.findChildren(QPushButton)])
        self.window.navigate("drivers")
        self.wait()
        self.api.plan.return_value = "dry run"
        with patch.object(app, "details", return_value=False):
            self.click("Plan · 02:00.0")
        self.api.plan.assert_called_once_with(["drivers", "install", "--pci", "02:00.0"])
        self.api.apply.assert_not_called()

    def test_cannot_start_second_mutation_or_close_mid_operation(self):
        gate = threading.Event()
        self.addCleanup(gate.set)
        self.window.write(lambda: gate.wait(2), self.window.success)
        self.window.write(self.api.apply, self.window.success)
        self.window.escape()
        self.assertTrue(self.window.jobs.writing)
        self.assertFalse(self.window.close())
        gate.set()
        self.wait()
        self.api.apply.assert_not_called()
        self.assertIn("Done", self.labels())

    def test_reject_root(self):
        with patch("os.geteuid", return_value=0), patch.object(app, "QApplication") as qt:
            self.assertEqual(app.run(), 2)
            qt.assert_not_called()
