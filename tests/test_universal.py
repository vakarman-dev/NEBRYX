"""Public CLI and safe plan execution, with no live mutation commands."""
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from nebryx_cli import api, cli, config, history, platform, providers
from nebryx_cli.execution import perform
from nebryx_cli.models import Change, OperationPlan, PackageRef
from nebryx_cli.sources import Unavailable
from nebryx_cli.storage import lock
from nebryx_cli.ui import Console


class Universal(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, XDG_STATE_HOME=str(self.home / "state"),
                                     XDG_CONFIG_HOME=str(self.home / "config")))
        self.out = self.enterContext(patch("sys.stdout", io.StringIO()))
        self.enterContext(patch("sys.stdin", io.StringIO()))
        self.enterContext(patch("os.geteuid", return_value=os.getuid() or 1000))
        self.host = self.enterContext(patch("nebryx_cli.platform.detect",
            return_value=platform.Platform("debian", "Debian", "x86_64", "6.12", "APT", False)))
        self.plan = OperationPlan("install", "APT", ("sudo", "apt-get", "install", "abc"),
                                  (Change("install", "abc", new="3", requested=True),))
        self.run = self.enterContext(patch("nebryx_cli.runner.run", return_value=0))
        self.enterContext(patch("subprocess.run", side_effect=AssertionError("unexpected command")))

    def invoke(self, *args):
        return cli.main(["nebryx", *args])

    def test_incompatible_source_and_ambiguous_flags(self):
        self.assertEqual(self.invoke("install", "abc", "--pacman"), 1)
        self.assertIn("Debian", self.out.getvalue())
        self.assertEqual(self.invoke("install", "abc", "--apt", "--aur"), 2)
        self.assertEqual(self.invoke("install", "abc", "--apt", "--user"), 2)
        self.run.assert_not_called()

    def test_apt_preview_and_history(self):
        with patch.object(providers.Apt, "search", return_value=[PackageRef("abc", "abc", "APT")]), \
             patch.object(providers.Apt, "plan_install", return_value=self.plan):
            self.assertEqual(self.invoke("установить", "abc", "--apt", "--dry-run"), 0)
            self.assertIn("sudo apt-get install abc", self.out.getvalue())
            self.assertEqual(self.invoke("install", "abc", "--apt"), 130)
        self.assertEqual([e["status"] for e in api.history()], ["cancelled", "planned"])
        self.assertEqual(self.invoke("история", "показать", api.history()[0]["id"]), 0)
        self.run.assert_not_called()

    def test_unsupported_system_allows_flatpak_only(self):
        self.host.return_value = platform.Platform("other", "Other", "x86_64", "", "", True)
        with patch.object(providers.Flatpak, "list", return_value=[]):
            self.assertEqual(self.invoke("список"), 0)
        self.assertIn("не поддерживается", self.out.getvalue())
        self.assertEqual(self.invoke("update", "--apt"), 1)

    def test_no_mutating_dry_run(self):
        with patch.object(providers.Apt, "plan_update", return_value=self.plan), \
             patch.object(providers.Apt, "clean", return_value=self.plan), \
             patch.object(providers.Apt, "plan_deb", return_value=self.plan):
            for args in (["обновить"], ["clean"], ["install-deb", "local.deb"]):
                self.assertEqual(self.invoke(*args, "--dry-run"), 0)
        self.run.assert_not_called()

    def test_lock_and_changed_plan(self):
        with lock(), self.assertRaises(Unavailable):
            perform(Console(), [self.plan], False, confirm=False)
        with self.assertRaises(Unavailable):
            perform(Console(), [self.plan], False, confirm=False, refresh=lambda: [])
        self.run.assert_not_called()

    def test_partial_and_secrets(self):
        self.run.side_effect = [0, 7]
        self.assertEqual(perform(Console(), [self.plan, self.plan], False, confirm=False), 1)
        self.assertEqual(api.history()[0]["status"], "partial")
        for string in ("password: sensitive", "https://a:sensitive@example.org/",
                       "Authorization: Bearer sensitive", "api_key=sensitive"):
            self.assertNotIn("sensitive", history.redact(string))
        for ext in (".json", ".txt"):
            path = self.home / ("export" + ext)
            api.export_history(path)
            self.assertIn("partial", path.read_text())
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_settings_filter_and_migration(self):
        folder = self.home / "config/nebryx"
        folder.mkdir(parents=True)
        path = folder / "settings.json"
        path.write_text('{"theme":"dark"}')
        self.assertEqual(config.settings()["theme"], "dark")
        self.assertNotIn("schema", path.read_text())
        config.save_settings({"sources": ["Flathub"]})
        self.assertIn("schema", path.read_text())
        with self.assertRaises(Unavailable):
            providers.selected()
        self.assertEqual(providers.selected("APT"), ["APT"])
        for bad in ({"allow_unauthenticated": True}, {"token": "secret"}, {"history_limit": 0}):
            with self.assertRaises(ValueError):
                config.save_settings(bad)

    def test_history_limits_and_symlinks(self):
        config.save_settings({"history_limit": 10})
        for i in range(12):
            perform(Console(), [self.plan], True)
        self.assertEqual(len(api.history()), 10)
        state = self.home / "state/nebryx"
        self.assertEqual(state.stat().st_mode & 0o777, 0o700)
        path = self.home / "export.json"
        path.symlink_to(state / "history.json")
        with self.assertRaises(ValueError):
            api.export_history(path)
