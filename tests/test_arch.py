"""Non-mutating Pacman/AUR checks for clean Arch and CachyOS fixtures."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from nebryx_cli import sources
from nebryx_cli.arch import Aur, Pacman
from nebryx_cli.sources import Unavailable


class ArchTests(unittest.TestCase):
    def test_cachyos_repo_priority(self):
        with patch.object(sources, "read", side_effect=[
                ["cachyos linux-cachyos-headers 6.18-2",
                 "extra linux-cachyos-headers 6.18-1"],
                ["linux-cachyos-headers 6.17-1"]]):
            ref = Pacman().info("linux-cachyos-headers")
        self.assertEqual((ref.installed, ref.candidate, ref.origin),
                         ("6.17-1", "6.18-2", "cachyos"))

    def test_local_inventory_without_sync_databases(self):
        warning = "warning: database file for 'core' does not exist (use '-Sy' to download)"
        with patch("subprocess.run", side_effect=[
                subprocess.CompletedProcess([], 0, "bash\n", warning),
                subprocess.CompletedProcess([], 0, "bash 5.3\n", warning),
                subprocess.CompletedProcess([], 0, "bash\n", warning),
                subprocess.CompletedProcess([], 0, "bash\n", warning + "\nwarning: invalid db")
        ]) as manager:
            self.assertEqual(Aur().list()[0].id, "bash")
            self.assertEqual(Pacman().versions()[0].installed, "5.3")
            with self.assertRaises(Unavailable):
                Pacman().plan_update()
            with self.assertRaisesRegex(Unavailable, "invalid db"):
                Pacman().list()
            self.assertEqual([call.args[0][1] for call in manager.call_args_list],
                             ["-Qq", "-Q", "-Slq", "-Qq"])

    def test_native_install_does_not_refresh(self):
        self.assertEqual(Pacman().plan_install("bash").argv,
                         ("sudo", "pacman", "-S", "--needed", "bash"))
        for value in ("--danger", "../local", "foo bar", "foo;rm", "foo\n"):
            for fn in (Pacman().plan_install, Aur().plan_remove, Aur().plan_install):
                with self.assertRaises(Unavailable):
                    fn(value)

    @patch("os.geteuid", return_value=1000)
    def test_aur_helper_and_review(self, _):
        for command in ("yay", "paru"):
            with patch("shutil.which", side_effect=lambda exe: exe == command):
                plan = Aur().plan_install("foo")
                self.assertEqual(plan.argv, (command, "-S", "--aur", "--needed", "foo"))
                self.assertIn("PKGBUILD", plan.warnings[0])
                self.assertFalse(plan.requires_root)
                self.assertEqual(Aur().plan_update(preview=False).argv, (command, "-Syu"))
        with patch("shutil.which", return_value=None):
            with self.assertRaisesRegex(Unavailable, "yay или paru"):
                Aur().plan_install("foo")
            self.assertEqual(Aur().plan_remove("foo").argv, ("sudo", "pacman", "-R", "foo"))

    @patch("os.geteuid", return_value=0)
    def test_no_root_aur(self, _):
        for fn in (lambda: Aur().plan_install("foo"), Aur().plan_update):
            with self.assertRaisesRegex(Unavailable, "root"):
                fn()

    @patch("shutil.which", side_effect=lambda exe: exe == "pacman-conf")
    def test_update_preview_only(self, _):
        with patch.object(sources, "read", side_effect=[
                ["foo", "bar"], ["foo\t2.0\t128", "bar\t1.0\t1"], ["foo 1.0"],
                ["linux"], [], ["glibc"]]) as read:
            plan = Pacman().plan_update()
        self.assertEqual(plan.argv, ("sudo", "pacman", "-Syu"))
        self.assertEqual(plan.size, 129)
        self.assertEqual([(c.package, c.action, c.old, c.new) for c in plan.changes],
                         [("foo", "upgrade", "1.0", "2.0"), ("bar", "install", "", "1.0")])
        self.assertTrue(any("IgnorePkg: linux" in w for w in plan.warnings))
        self.assertTrue(any("пропущено" in w for w in plan.warnings))
        self.assertEqual([c.args[1] for c in read.call_args_list][:3], ["-Slq", "-Sup", "-Q"])

    @patch("os.geteuid", return_value=1000)
    @patch("shutil.which", side_effect=lambda exe: exe == "paru")
    def test_one_upgrade_and_no_partial_refresh(self, *_):
        with patch.object(sources, "read", side_effect=[["foo"], [], []]), \
                patch("subprocess.run", return_value=subprocess.CompletedProcess(
                    [], 0, "foo-git\n", "")) as manager:
            plan = Aur().plan_update()
            self.assertEqual(manager.call_args.args[0], ("paru", "-Qua", "-q"))
            self.assertEqual(plan.argv, ("paru", "-Syu"))
            self.assertEqual(plan.changes[0].package, "foo-git")

    @patch.object(sources, "aur_rpc", return_value=[
        {"Name": "foo", "Version": "1"}, {"Name": "foo-bin", "Version": "2"}])
    def test_aur_exact_lookup(self, _):
        self.assertEqual([p.id for p in Aur().search("FOO")], ["foo"])
        self.assertEqual([p.candidate for p in Aur().search("foo", True)], ["1", "2"])

    def test_cache_size_and_retention(self):
        with tempfile.TemporaryDirectory() as folder:
            pkg = Path(folder) / "old.pkg.tar.zst"
            pkg.write_bytes(b"test")
            with patch.object(sources, "read", return_value=[str(pkg) + "\0"]) as read:
                plan = Pacman().clean()
            self.assertIn("-d", read.call_args.args)
            self.assertEqual(plan.files, (str(pkg),))
            self.assertEqual(plan.size, 4)
            self.assertEqual(plan.argv, ("sudo", "paccache", "-r", "-k", "3"))
            self.assertTrue(pkg.exists())
