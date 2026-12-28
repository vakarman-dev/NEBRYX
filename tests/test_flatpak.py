"""Flatpak scope and offline fixtures. No remote or local database needed."""
import subprocess
import unittest
from unittest.mock import patch

from nebryx_cli import sources
from nebryx_cli.flatpak import Flatpak
from nebryx_cli.sources import Unavailable


class FlatpakTests(unittest.TestCase):
    def test_explicit_scope_and_id_precedence(self):
        with patch.object(sources, "read", side_effect=[
                ["flathub"], ["org.test.App\tExample", "org.test.B\torg.test.App"]]) as read:
            refs = Flatpak("--system").search("ORG.TEST.APP")
            self.assertEqual([(x.id, x.scope) for x in refs], [("org.test.App", "--system")])
            self.assertTrue(all(call.args[2] == "--system" for call in read.call_args_list))
            plan = Flatpak(refs[0].scope).plan_install(refs[0].id)
            self.assertEqual(plan.argv, ("flatpak", "install", "--system", "flathub", "org.test.App"))

    def test_missing_remote_never_added(self):
        with patch.object(sources, "read", return_value=["other"]) as read:
            with self.assertRaisesRegex(Unavailable, "Не настроен Flathub"):
                Flatpak("--user").search("example")
        self.assertEqual(read.call_count, 1)
        self.assertEqual(read.call_args.args, ("flatpak", "remotes", "--user", "--columns=name"))

    def test_offline_query_is_bounded(self):
        with patch("subprocess.run", side_effect=subprocess.TimeoutExpired("flatpak", 20)) as run:
            with self.assertRaisesRegex(Unavailable, "не отвечает"):
                Flatpak().search("example")
        self.assertEqual(run.call_args.kwargs["timeout"], 20)

    def test_scoped_updates(self):
        with patch.object(sources, "read", return_value=["org.test.App\t1.0"]) as read:
            plan = Flatpak("--user").plan_update()
        self.assertEqual(read.call_args.args[:4], ("flatpak", "remote-ls", "--user", "--updates"))
        self.assertEqual(plan.changes[0].new, "1.0")
        self.assertEqual(plan.argv, ("flatpak", "update", "--user"))

    def test_local_only_inventory(self):
        with patch.object(sources, "read", side_effect=[
                ["org.test.App\tApp\tother\t3"], ["org.test.App\tApp\tflathub\t4"]]) as read:
            refs = Flatpak().versions()
        self.assertTrue(all(c.args[1] == "list" for c in read.call_args_list))
        self.assertEqual([(r.scope, r.installed, r.origin) for r in refs],
                         [("--user", "3", "other"), ("--system", "4", "flathub")])

    def test_validation(self):
        with self.assertRaises(ValueError):
            Flatpak("--invalid")
        with self.assertRaises(Unavailable):
            Flatpak("--user").plan_install("--invalid")
        with self.assertRaises(Unavailable):
            Flatpak().plan_remove("org.test.Example")
        self.assertTrue(Flatpak().clean().blocked)
