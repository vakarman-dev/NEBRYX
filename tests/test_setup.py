import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "install.sh"


class Setup(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.prefix = Path(temp.name) / "Пример пути"
        self.bin = self.prefix / "bin"

    def run_script(self, *args):
        return subprocess.run([SCRIPT, "--prefix", self.prefix, *args], text=True,
                              capture_output=True, check=False)

    def test_roundtrip(self):
        for _ in range(2):
            result = self.run_script()
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual({item.name for item in self.bin.iterdir()},
                         {"nebryx", "установить", "удалить", "найти", "обновить", "очистить",
                          "список", "диагностика", "помощь", "версия", "драйверы", "история",
                          "резервная-копия"})
        self.assertFalse((self.bin / "install").exists())
        for item in self.bin.iterdir():
            self.assertTrue(item.is_symlink() and os.access(item, os.X_OK))
            self.assertEqual(item.resolve(), self.prefix / "lib/nebryx/nebryx")
        env = dict(os.environ, PATH=f"{self.bin}:/usr/bin")
        ru, en = [subprocess.check_output(["bash", "--norc", "-c", cmd], env=env)
                  for cmd in ("помощь", "nebryx --help")]
        self.assertEqual(ru, en)
        self.assertIn(b"nebryx install", en)
        self.assertNotIn(b"\x1b", en)
        self.assertEqual(self.run_script("--uninstall").returncode, 0)
        self.assertFalse((self.prefix / "lib/nebryx").exists())
        self.assertFalse(list(self.bin.iterdir()))

    def test_collision(self):
        self.bin.mkdir(parents=True)
        other = self.bin / "помощь"
        other.write_text("test")
        self.assertNotEqual(self.run_script().returncode, 0)
        self.assertFalse((self.bin / "nebryx").exists())
        self.assertEqual(self.run_script("--uninstall").returncode, 0)
        self.assertEqual(other.read_text(), "test")

    def test_uninstall_preserves_other_files(self):
        self.assertEqual(self.run_script().returncode, 0)
        other = self.bin / "список"
        other.unlink()
        other.write_text("test")
        self.assertEqual(self.run_script("--uninstall").returncode, 0)
        self.assertEqual(other.read_text(), "test")
