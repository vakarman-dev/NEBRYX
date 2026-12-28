"""APT fixtures exercise native argv, simulator parsing and safety interlocks."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from nebryx_cli import apt
from nebryx_cli.sources import Unavailable


POLICY = """editor-x:
  Installed: (none)
  Candidate: 2:1.0-1
  Version table:
     2:2.0-1 100
        100 https://mirror.invalid unstable/main amd64 Packages
     2:1.0-1 990
        990 https://login:password@mirror.invalid trixie/main amd64 Packages
"""
INSTALL = """1 upgraded, 2 newly installed, 0 to remove and 0 not upgraded.
Inst libdep [1] (2 Debian:13 [amd64])
Inst helper (2 Debian:13 [amd64])
Inst editor-x (2:1.0-1 Debian:13 [amd64])
Conf editor-x (2:1.0-1 Debian:13 [amd64])
"""
DPKG = ("bash\tamd64\t5.2\tii \tyes\tno\trequired\n"
        "libdep:amd64\tamd64\t1\tii \tno\tno\toptional\n"
        "libdep:i386\ti386\t1\thi \tno\tno\toptional\n"
        "old-pkg\tall\t0.1\trc \tno\tno\toptional\n")


class AptTests(unittest.TestCase):
    def setUp(self):
        self.provider = apt.Apt()
        self.simulation = INSTALL
        self.policy = POLICY
        self.db = DPKG
        self.indexes = "500 https://mirror.invalid trixie/main amd64 Packages\n"
        self.providers = ""
        self.deb = "Package: editor-x\nVersion: 2:1.0-1\nArchitecture: all\n"
        self.lock = self.enterContext(patch.object(apt, "_locks", return_value=[]))
        self.trust = self.enterContext(patch.object(apt, "_signature_risks", return_value=[]))
        self.space = self.enterContext(patch.object(apt.shutil, "disk_usage"))
        self.space.return_value.free = 2 ** 30
        self.process = self.enterContext(patch.object(subprocess, "run", side_effect=self.respond))

    def respond(self, argv, **kwargs):
        self.assertEqual(kwargs["env"]["LC_ALL"], "C")
        self.assertGreater(kwargs["timeout"], 0)
        self.assertFalse(kwargs.get("shell"))
        if argv == ("apt-cache", "policy"):
            data = self.indexes
        elif argv[:3] == ("apt-cache", "policy", "--"):
            data = self.policy
        elif argv[:3] == ("apt-cache", "--names-only", "search"):
            data = "g++ - GNU compiler\n"
        elif argv[:3] == ("apt-cache", "show", "--"):
            data = "Installed-Size: 10\nSize: 100\n\n" * len(argv[3:])
        elif argv[:2] == ("apt-cache", "showpkg"):
            data = "Reverse Provides: \n" + self.providers
        elif argv[0] == "dpkg-query":
            data = self.db
        elif argv == ("dpkg", "--print-architecture"):
            data = "amd64\n"
        elif argv == ("dpkg", "--print-foreign-architectures"):
            data = "i386\n"
        elif argv[:2] == ("dpkg-deb", "--field"):
            data = self.deb
        elif argv[:2] == ("apt-get", "-s"):
            data = self.simulation
        elif argv[0] == "apt-config":
            data = "ARCHIVES='/var/cache/apt/archives/'"
        else:
            self.fail(f"unexpected command: {argv}")
        return subprocess.CompletedProcess(argv, 0, data, "")

    def test_inventory_is_local_keeps_multiarch_and_ignores_removed(self):
        refs = self.provider.list()
        self.assertEqual([r.id for r in refs], ["bash", "libdep:amd64", "libdep:i386"])
        self.assertEqual(refs[0].installed, "5.2")
        self.assertEqual(self.process.call_count, 1)

    def test_policy_pinning_and_origin(self):
        item = self.provider.info("editor-x:amd64")
        self.assertEqual(item.id, "editor-x:amd64")
        self.assertEqual(item.candidate, "2:1.0-1")
        self.assertIn("trixie", item.origin)
        self.assertNotIn("unstable", item.origin)
        self.assertNotIn("password", item.origin)
        self.assertEqual(self.provider.search("editor-x:i386"), [])

    def test_empty_missing_index_virtual_and_no_candidate_are_distinct(self):
        self.policy = ""
        self.assertEqual(self.provider.search("unavailable"), [])
        self.indexes = ""
        with self.assertRaisesRegex(Unavailable, "Индексы"):
            self.provider.search("unavailable")
        self.policy = POLICY.replace("Candidate: 2:1.0-1", "Candidate: (none)")
        with self.assertRaisesRegex(Unavailable, "нет кандидата"):
            self.provider.info("editor-x")
        self.providers = "editor-pro 3.0 (= )\n"
        with self.assertRaisesRegex(Unavailable, "editor-pro"):
            self.provider.info("editor-x")

    def test_exact_name_never_uses_implicit_regex_or_flags(self):
        self.assertEqual(self.provider.search("edit.r-x"), [])
        self.process.reset_mock()
        for bad in ("--yes", "../x.deb", "blah=42", "a;id", "foo:all", "pkg:any", "foo*"):
            with self.subTest(name=bad), self.assertRaises(Unavailable):
                self.provider.plan_install(bad)
        self.process.assert_not_called()
        self.assertEqual(self.provider.search("g++", partial=True)[0].id, "g++")
        self.assertEqual(self.process.call_args.args[0][-1], r"g\+\+")

    def test_install_preview_explicit_target_dependencies_and_size(self):
        plan = self.provider.plan_install("editor-x")
        self.assertFalse(plan.blocked)
        self.assertEqual(plan.size, 300)
        self.assertEqual([c.requested for c in plan.changes], [False, False, True])
        self.assertEqual([c.action for c in plan.changes], ["upgrade", "install", "install"])
        self.assertEqual(plan.argv, ("sudo", "apt-get", "--no-remove", "install", "--", "editor-x=2:1.0-1"))
        self.assertIn(("apt-get", "-s", "install", "--", "editor-x=2:1.0-1"),
                      [c.args[0] for c in self.process.call_args_list])

    def test_update_does_not_refresh_or_dist_upgrade(self):
        self.simulation = ("The following packages have been kept back:\n  libdep:i386\n"
                           "1 upgraded, 0 newly installed, 0 to remove and 1 not upgraded.\n"
                           "Inst libdep [1] (2 Debian:13 [amd64])\n")
        plan = self.provider.plan_update()
        self.assertEqual(plan.argv, ("sudo", "apt-get", "--no-remove", "upgrade"))
        self.assertFalse(plan.blocked)
        self.assertIn("hold: libdep:i386", plan.warnings)
        self.assertIn("Пропущены APT: libdep:i386", plan.warnings)
        self.assertEqual(self.provider.plan_refresh().argv[-1], "update")
        self.simulation = self.simulation.replace("Inst libdep ", "Inst libdep:i386 ")
        self.assertIn("hold", self.provider.plan_update().blocked)

    @patch("platform.freedesktop_os_release", return_value={"ID": "debian", "VERSION_CODENAME": "trixie"})
    def test_explicit_full_upgrade_and_mixed_releases(self, _):
        self.indexes += "     release o=Debian,a=stable-security,n=trixie-security,l=Debian-Security\n"
        plan = self.provider.plan_full_upgrade()
        self.assertFalse(plan.blocked)
        self.assertEqual(plan.argv, ("sudo", "apt-get", "--no-remove", "dist-upgrade"))
        self.assertIn(("apt-get", "-s", "dist-upgrade"), [c.args[0] for c in self.process.call_args_list])
        self.simulation = "0 upgraded, 0 newly installed, 1 to remove.\nRemv helper [1]\n"
        self.assertIn("Незапрошенное удаление", self.provider.plan_full_upgrade().blocked)
        self.simulation = INSTALL
        self.indexes += "     release o=Debian,a=stable,n=forky,l=Debian\n"
        self.assertIn("forky", self.provider.plan_update().blocked)
        self.assertIn("forky", self.provider.plan_full_upgrade().blocked)
        self.indexes += "     release o=Ubuntu,n=noble\n"
        self.assertIn("Ubuntu", self.provider.check()["release"])

    def test_protected_and_unrequested_removals(self):
        self.simulation = "0 upgraded, 0 newly installed, 1 to remove and 0 not upgraded.\nRemv bash [5.2]\n"
        self.assertIn("Защищённый", self.provider.plan_remove("bash").blocked)
        self.simulation = self.simulation.replace("bash", "helper")
        self.assertIn("Незапрошенное", self.provider.plan_remove("libdep").blocked)
        plan = self.provider.plan_remove("helper")
        self.assertFalse(plan.blocked)
        self.assertEqual(plan.argv, ("sudo", "apt-get", "remove", "--", "helper"))

    def test_invalid_simulator_or_version_change(self):
        self.simulation = INSTALL.replace("Inst editor-x", "Inst changed")
        self.assertTrue(self.provider.plan_install("editor-x").blocked)
        self.simulation = INSTALL.replace("2:1.0-1", "3.0")
        self.assertTrue(self.provider.plan_install("editor-x").blocked)
        self.simulation = INSTALL.replace("Inst helper", "???")
        with self.assertRaises(Unavailable):
            self.provider.plan_install("editor-x")

    def test_lock_signature_disk_and_missing_indexes(self):
        self.lock.return_value = ["/var/lib/dpkg/lock"]
        self.assertIn("занят", self.provider.plan_install("editor-x").blocked)
        self.lock.return_value = []
        self.space.return_value.free = 1
        self.assertIn("места", self.provider.plan_install("editor-x").blocked)
        self.indexes = ""
        self.assertIn("индексов", self.provider.plan_update().blocked)
        self.trust.return_value = ["unsigned"]
        self.assertIn("unsigned", self.provider.plan_refresh().blocked)

    def test_timeouts_offline_and_cancellation(self):
        self.process.side_effect = subprocess.TimeoutExpired("apt-cache", 45)
        with self.assertRaisesRegex(Unavailable, "не отвечает"):
            self.provider.search("editor-x")
        self.process.side_effect = None
        self.process.return_value = subprocess.CompletedProcess([], 100, "", "Temporary failure resolving")
        with self.assertRaisesRegex(Unavailable, "Temporary failure"):
            self.provider.plan_install("editor-x")
        self.process.return_value = subprocess.CompletedProcess([], -2, "", "")
        with self.assertRaises(KeyboardInterrupt):
            self.provider.list()

    def test_explicit_deb_metadata_and_foreign_arch(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "my package.deb"
            with self.assertRaises(Unavailable):
                self.provider.plan_deb(str(path))
            path.write_bytes(b"fixture")
            plan = self.provider.plan_deb(str(path))
            self.assertFalse(plan.blocked)
            self.assertEqual(plan.argv[-1], str(path))
            self.assertIn("root", plan.warnings[0])
            self.assertIn("SHA-256", plan.warnings[1])
            path.write_bytes(b"changed")
            self.assertNotEqual(plan, self.provider.plan_deb(str(path)))
            self.deb = self.deb.replace("all", "arm64")
            with self.assertRaisesRegex(Unavailable, "архитектура"):
                self.provider.plan_deb(str(path))
            self.deb = "Package: --yes\nArchitecture: all\nVersion: 1.0"
            with self.assertRaises(Unavailable):
                self.provider.plan_deb(str(path))

    def test_clean_is_read_only_and_refuses_unknown_cache_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "pkg.deb"
            archive.write_bytes(b"data")
            with patch.object(Path, "glob", return_value=[archive]):
                plan = self.provider.clean()
            self.assertEqual(plan.files, (str(archive),))
            self.assertEqual(plan.size, 4)
            self.assertEqual(archive.read_bytes(), b"data")
        with patch.object(apt, "_read", return_value="ARCHIVES='/home/user/'"):
            with self.assertRaises(Unavailable):
                self.provider.clean()
