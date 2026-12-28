"""Partial update previews must not permit execution of the remaining steps."""
import unittest
from unittest.mock import Mock, patch

from nebryx_cli import api, execution, providers
from nebryx_cli.models import Change, OperationPlan
from nebryx_cli.sources import Unavailable
from tests import test_gui


class Previews(unittest.TestCase):
    def test_partial_preview_blocks_all_changes_and_preserves_other_scope(self):
        apt = OperationPlan("update", "APT", ("sudo", "apt-get", "upgrade"),
                            (Change("upgrade", "bash"),))
        system = OperationPlan("update", "Flathub", ("flatpak", "update", "--system"),
                               (Change("upgrade", "org.example.App"),))
        with patch.object(providers, "selected", return_value=["APT", "Flathub"]), \
                patch.object(providers, "settings", return_value={"scope": ""}), \
                patch.object(providers.Apt, "plan_update", return_value=apt), \
                patch.object(providers.Flatpak, "plan_update", side_effect=[Unavailable("offline"), system]):
            plans = providers.updates()
        self.assertEqual((plans[0], plans[2]), (apt, system))
        self.assertIn("--user", plans[1].blocked)
        with patch.object(providers, "updates", return_value=plans):
            summary = api.update_summary()
        self.assertFalse(summary["actionable"])
        self.assertIn("offline", summary["blocked"])
        self.assertIn("bash", summary["text"])
        self.assertIn("org.example.App", summary["text"])
        ui = Mock()
        with patch.object(execution.history, "record"), patch("subprocess.Popen") as manager:
            self.assertEqual(execution.perform(ui, plans, False), 1)
            ui.confirm.assert_not_called()
            manager.assert_not_called()

    def test_read_only_plans(self):
        empty = OperationPlan("clean", "APT", ())
        with patch("nebryx_cli.drivers.plan_install", return_value=[empty]), \
                patch.object(providers, "provider") as adapter, \
                patch("nebryx_cli.backup.preview", return_value="preview"), \
                patch("nebryx_cli.backup.kind", return_value="packages") as kind, \
                patch("nebryx_cli.backup.restore_plans", return_value=[]):
            adapter.return_value.clean.return_value = empty
            for args in (["clean", "--apt"], ["drivers", "install"], ["backup", "restore", "path"]):
                self.assertIsInstance(api.plan(args), api.ReadOnlyPreview)
            kind.return_value = "config"
            self.assertNotIsInstance(api.plan(["backup", "restore", "path"]), api.ReadOnlyPreview)


@unittest.skipUnless(test_gui.QApplication, "optional PySide6 GUI")
class DesktopPreviews(unittest.TestCase):
    def test_update_button_requires_a_command(self):
        from nebryx_gui import app
        from PySide6.QtWidgets import QPushButton
        qt = test_gui.QApplication.instance() or test_gui.QApplication(["nebryx"])
        with patch.object(api, "settings", return_value={"language": "en", "theme": "dark",
                                                        "large_text": False}), \
                patch.object(app.Window, "read"):
            window = app.Window()
        self.addCleanup(window.deleteLater)
        self.addCleanup(window.close)
        for argv in ((), ("sudo", "pacman", "-Syu")):
            plan = OperationPlan("update", "Pacman" if argv else "APT", argv)
            with patch.object(providers, "updates", return_value=[plan]), \
                    patch.object(window, "read", side_effect=lambda work, done: done(work())):
                window.navigate("updates")
                qt.processEvents()
                actions = [b.text() for b in window.content.findChildren(QPushButton)]
                self.assertEqual("Apply" in actions, bool(argv))
        with patch.object(app, "details", return_value=True) as dialog, patch.object(window, "write") as write:
            window.confirm(api.ReadOnlyPreview("no changes"), ["clean"])
            self.assertEqual(len(dialog.call_args.args), 3)
            write.assert_not_called()
