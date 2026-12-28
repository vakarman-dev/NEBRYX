from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from nebryx_cli import system
from nebryx_cli.platform import Platform
from nebryx_cli.sources import Unavailable


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.machine = Platform("debian", "Debian 13", "amd64", "6.12", "APT", False)
        self.enterContext(patch("nebryx_cli.platform.detect", return_value=self.machine))
        self.gpus = self.enterContext(patch("nebryx_cli.driver_hardware.scan", return_value=[]))
        self.host = self.enterContext(patch("nebryx_cli.driver_hardware.host"))
        self.host.return_value.free = 2 ** 30
        self.host.return_value.summary.return_value = {"DKMS": "unknown"}

    def test_overview_local_only(self):
        self.gpus.return_value = [SimpleNamespace(name=name) for name in ("GPU 1", "GPU 2")]
        recent = dict(time="2026-03-20", backend="APT", action="install", status="failed")
        with patch("nebryx_cli.system._fields", side_effect=[
                {"model name": "CPU"}, {"MemAvailable": "1048576 kB", "MemTotal": "2097152 kB"}]), \
                patch("nebryx_cli.history.history", return_value=[recent]), \
                patch("nebryx_cli.providers.provider", side_effect=AssertionError):
            data = system.overview()
        self.assertEqual(data["gpu"], "GPU 1, GPU 2")
        self.assertEqual(data["cpu"], "CPU")
        self.assertEqual(data["sources"], "APT")
        self.assertEqual(data["memory"], "1.0 / 2.0 GiB")
        self.assertIn("failed", data["last"])

    def test_missing_data(self):
        with patch("nebryx_cli.system._fields", return_value={}), \
                patch("nebryx_cli.history.history", side_effect=ValueError), \
                patch("shutil.disk_usage", side_effect=OSError):
            data = system.overview()
        for key in ("gpu", "cpu", "last", "storage", "memory"):
            self.assertEqual(data[key], "не определено")

    def test_apt_issues(self):
        with patch("nebryx_cli.system.read", return_value=["half installed"]) as run, \
                patch("nebryx_cli.providers.provider") as provider:
            provider.return_value.check.return_value = {
                "locks": "dpkg busy", "signatures": "unknown", "indexes": "OK (1)"}
            report = system.diagnostics()
        run.assert_called_once_with("dpkg", "--audit")
        self.assertTrue(report["dpkg --audit"].startswith("!"))
        self.assertEqual(report["APT · locks"], "! dpkg busy")
        self.assertEqual(report["APT · signatures"], "unknown")
        self.assertEqual(report["APT · indexes"], "OK (1)")

    def test_arch_read_only(self):
        with TemporaryDirectory() as root:
            lock = Path(root) / "db.lck"
            lock.touch()
            with patch("nebryx_cli.system.read", side_effect=[
                    Unavailable("database error"), ["core", "extra"], ["PackageRequired"],
                    [], ["PackageNever"], [root]]) as query:
                report = system._arch_audit()
            self.assertTrue(lock.exists())
            self.assertEqual(query.call_args_list[0].args, ("pacman", "-Dk"))
            self.assertEqual(report["pacman -Dk"], "! database error")
            self.assertEqual(report["SigLevel · core"], "PackageRequired")
            self.assertTrue(report["SigLevel · extra"].startswith("!"))
            self.assertTrue(report["Pacman lock"].startswith("!"))

    def test_provider_error_does_not_hide_other_results(self):
        machine = Platform("debian", "Debian 13", "amd64", "6.12", "APT", True)
        with patch("nebryx_cli.platform.detect", return_value=machine), \
                patch("nebryx_cli.system.read", return_value=[]), \
                patch("nebryx_cli.providers.provider") as provider:
            provider.return_value.check.side_effect = [
                Unavailable("timeout https://user:pass@repo"), {"Flathub": "OK"}]
            data = system.diagnostics()
        self.assertIn("timeout", data["APT"])
        self.assertNotIn("user:pass", data["APT"])
        self.assertEqual(data["Flathub"], "OK")
        self.assertIn("DKMS", data)
