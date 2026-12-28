"""User installation ownership, migration and collision regressions."""
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class Migration(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.prefix = self.home / "Пример & пути"
        self.lib = self.prefix / "lib/nebryx"
        (self.lib / "nebryx_cli").mkdir(parents=True)
        self.marker = self.lib / ".nebryx-cli"
        self.marker.touch()  # Legacy 2.0 marker.
        self.launcher = self.lib / "nebryx"
        self.launcher.write_text("legacy")
        self.bin = self.prefix / "bin"
        self.bin.mkdir()
        (self.bin / "nebryx").symlink_to("../lib/nebryx/nebryx")

    def invoke(self, *args, success=True):
        result = subprocess.run([ROOT / "install.sh", "--prefix", self.prefix, *args],
                                text=True, capture_output=True)
        self.assertEqual(result.returncode == 0, success, result.stderr)

    def test_v2_upgrade_and_uninstall(self):
        mine = self.lib / "nebryx_cli/extra.py"
        mine.write_text("mine")
        self.invoke()
        self.assertIn(b"3.0.0", subprocess.check_output([self.bin / "версия"]))
        for directory in ("nebryx_cli", "nebryx_gui"):
            for path in (ROOT / directory).glob("*.py"):
                self.assertTrue((self.lib / directory / path.name).is_file(), path)
        self.invoke("--uninstall")
        self.assertEqual(mine.read_text(), "mine")
        self.assertFalse(self.launcher.exists())

    def test_legacy_marker_does_not_claim_new_paths(self):
        mine = self.lib / "nebryx_cli/api.py"
        mine.write_text("mine")
        self.invoke(success=False)
        self.assertEqual(self.launcher.read_text(), "legacy")
        self.invoke("--uninstall")
        self.assertEqual(mine.read_text(), "mine")

    def test_manifest_cannot_claim_arbitrary_file(self):
        mine = self.prefix / "mine"
        mine.write_text("mine")
        self.marker.write_text("nebryx\n../../mine\n")
        self.invoke("--uninstall", success=False)
        self.assertEqual(self.launcher.read_text(), "legacy")
        self.assertEqual(mine.read_text(), "mine")

    def test_intermediate_link_preflight(self):
        outside = self.home / "outside"
        outside.mkdir()
        (outside / "theme.json").write_text("mine")
        (self.lib / "assets").symlink_to(outside, target_is_directory=True)
        self.invoke(success=False)
        self.invoke("--uninstall", success=False)
        self.assertEqual((outside / "theme.json").read_text(), "mine")
        self.assertEqual(self.launcher.read_text(), "legacy")
