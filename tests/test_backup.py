import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from nebryx_cli import backup, config
from nebryx_cli.models import OperationPlan, PackageRef
from nebryx_cli.platform import Platform
from nebryx_cli.sources import Unavailable


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.home / "inventory.json"
        self.enterContext(patch.dict("os.environ", XDG_CONFIG_HOME=str(self.home)))
        self.machine = Platform("debian", "Debian 13", "amd64", "6.12", "APT", True)
        self.enterContext(patch("nebryx_cli.platform.detect", return_value=self.machine))
        self.apt = PackageRef("libtest:amd64", "libtest", "APT", installed="1:2.0-1",
                              origin="https://user:pass@example.org")
        self.app = PackageRef("org.example.Test", "Test", "Flathub", "--user", "1.0", origin="flathub")
        self.inventory = self.enterContext(patch("nebryx_cli.providers.installed",
                                                return_value=([self.apt, self.app], [])))

    def test_roundtrip(self):
        result = backup.backup("packages", self.path)
        self.inventory.assert_called_once_with(versions=True, all_sources=True)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(backup.kind(result), "packages")
        text = self.path.read_text()
        self.assertNotIn("user:pass", text)
        self.assertIn("1:2.0-1", text)
        self.assertIn("--user", text)
        self.assertIn("локально · 0", backup.preview(result))
        with patch("nebryx_cli.providers.provider", side_effect=AssertionError):
            self.assertEqual(backup.restore_plans(result), [])

    def test_missing_uses_current_native_plan(self):
        backup.backup("packages", self.path)
        self.inventory.return_value = ([self.app], [])
        expected = ("sudo", "apt-get", "--no-remove", "install", "--", "libtest:amd64=3.0")
        with patch("nebryx_cli.providers.provider") as provider:
            provider.return_value.plan_install.return_value = OperationPlan("install", "APT", expected)
            self.assertIn("libtest:amd64", backup.preview(self.path))
            provider.assert_not_called()
            plans = backup.restore_plans(self.path)
        self.assertEqual(len(plans), 1)
        self.assertEqual(plans[0].argv, expected)
        self.assertEqual(plans[0].action, "restore")
        provider.return_value.plan_install.assert_called_once_with("libtest:amd64")

    def test_flatpak_scope_preserved(self):
        backup.backup("packages", self.path)
        self.inventory.return_value = ([self.apt], [])
        with patch("nebryx_cli.providers.provider") as provider:
            provider.return_value.info.return_value = self.app
            provider.return_value.plan_install.return_value = OperationPlan("install", "Flathub", ())
            backup.restore_plans(self.path)
            provider.assert_called_once_with("Flathub", "--user")

    def test_broken_inventory_does_not_replace_good_file(self):
        self.path.write_text("good")
        self.inventory.return_value = ([self.apt], ["missing remote"])
        with self.assertRaises(Unavailable):
            backup.backup("packages", self.path)
        self.assertEqual(self.path.read_text(), "good")

    def test_no_remote_substitution(self):
        backup.backup("packages", self.path)
        data = json.loads(self.path.read_text())
        data["packages"][1]["remote"] = "elsewhere"
        self.path.write_text(json.dumps(data))
        for entries in ([self.apt, self.app], []):
            self.inventory.return_value = (entries, [])
            with self.assertRaisesRegex(Unavailable, "Flatpak"):
                backup.restore_plans(self.path)

    def test_no_command_imports(self):
        backup.backup("packages", self.path)
        original = self.path.read_text()
        for change in ({"argv": ["rm"]}, {"scope": "--user"}, {"source": "AUR"},
                       {"version": 5}, {"id": "--help"}, {"id": "libtest\n"}, {"id": "../pkg.deb"}):
            data = json.loads(original)
            data["packages"][0].update(change)
            self.path.write_text(json.dumps(data))
            with self.subTest(change=change), self.assertRaises(ValueError):
                backup.restore_plans(self.path)
        data = json.loads(original)
        data["packages"].append(data["packages"][0])
        self.path.write_text(json.dumps(data))
        with self.assertRaises(ValueError):
            backup.restore_plans(self.path)
        self.assertEqual(self.inventory.call_count, 1)

    def test_reject_foreign_architecture(self):
        backup.backup("packages", self.path)
        data = json.loads(self.path.read_text())
        data["arch"] = "arm64"
        self.path.write_text(json.dumps(data))
        with self.assertRaises(Unavailable):
            backup.restore_plans(self.path)

    def test_config_approval_covers_file_contents(self):
        config.save_settings({"theme": "light"})
        backup.backup("config", self.path)
        config.save_settings({"theme": "dark"})
        before = backup.preview(self.path)
        self.assertEqual(config.settings()["theme"], "dark")
        backup.restore_config(self.path, expected=before)
        self.assertEqual(config.settings()["theme"], "light")
        data = json.loads(self.path.read_text())
        data["settings"]["language"] = "en"
        self.path.write_text(json.dumps(data))
        with self.assertRaises(Unavailable):
            backup.restore_config(self.path, expected=before)
        self.assertEqual(config.settings()["language"], "ru")
        data["settings"]["token"] = "secret"
        self.path.write_text(json.dumps(data))
        with self.assertRaises(ValueError):
            backup.preview(self.path)

    def test_symlink(self):
        original = self.home / "file"
        original.write_text("safe")
        self.path.symlink_to(original)
        with self.assertRaises(ValueError):
            backup.backup("config", self.path)
        self.assertEqual(original.read_text(), "safe")
        with self.assertRaises(OSError):
            backup.kind(self.path)


class SnapshotTests(unittest.TestCase):
    @patch("shutil.which", return_value=None)
    def test_unsupported(self, _):
        self.assertIn("не подтверждена", backup.snapshots())

    @patch("shutil.which", return_value="exists")
    @patch("nebryx_cli.backup._btrfs_root", return_value=True)
    @patch("nebryx_cli.backup.read_json", side_effect=PermissionError)
    def test_positive_evidence(self, *_):
        with patch("nebryx_cli.backup.read", side_effect=[["root,/", "home,/home"], ["ID 12"]]) as run:
            status = backup.snapshots()
            self.assertIn("Snapper", status)
            self.assertIn("Btrfs", status)
            self.assertNotIn("Timeshift", status)
            self.assertEqual(run.call_args_list[1].args, ("btrfs", "subvolume", "list", "-s", "/"))
        with patch("nebryx_cli.backup.read", side_effect=Unavailable("permission denied")):
            self.assertIn("не подтверждена", backup.snapshots())
