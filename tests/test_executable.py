"""Run the real entry point with PATH containing only synthetic managers."""
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
MANAGER = r'''#!/usr/bin/python3 -B
from pathlib import Path
import os
import sys

exe = Path(sys.argv[0]).name
args = sys.argv[1:]
db = Path("db")
with open("log", "a") as out:
    print(exe, *args, file=out)
if exe == "pacman" and args == ["-Slq"]:
    print("firefox\nfirefox-beta")
elif exe == "pacman" and args == ["-Qq"]:
    print("bash")
    if db.exists():
        print(db.read_text())
elif exe == "sudo" and args == ["pacman", "-S", "--needed", "firefox"]:
    print(":: Retrieving packages...")
    print("\rfirefox-123-1-x86_64 [####] 25%", end="\r", flush=True)
    if os.getenv("FAIL"):
        print("\033[31merror: connection lost\033[0m")
        sys.exit(7)
    print("firefox-123-1-x86_64 [####] 100%")
    print("(1/1) installing firefox [####] 100%")
    db.write_text("firefox")
elif exe == "flatpak" and args == ["remotes", "--user", "--columns=name"]:
    print("flathub")
elif exe == "flatpak" and args == ["remote-ls", "--user", "--app",
                                   "--columns=application,name", "flathub"]:
    print("org.example.Test\tExample App")
elif exe == "flatpak" and args == ["list", "--user", "--app", "--columns=application,name,origin"]:
    if db.exists():
        print(db.read_text() + "\tExample App\tflathub")
elif exe == "flatpak" and args == ["install", "--user", "flathub", "org.example.Test"]:
    print("Installing 1/1… [####] 100%")
    db.write_text("org.example.Test")
else:
    sys.exit(99)
'''


class Executable(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        for manager in ("pacman", "sudo", "flatpak"):
            path = self.root / manager
            path.write_text(MANAGER)
            path.chmod(0o755)
        # Exercise the original launcher on a simulated Arch host, even on Debian.
        (self.root / "sitecustomize.py").write_text(
            "import platform\nplatform.freedesktop_os_release = lambda: {'ID': 'arch'}\n")
        self.env = {"PATH": str(self.root), "PYTHONPATH": str(self.root), "HOME": str(self.root), "LC_ALL": "C.UTF-8", "TERM": "xterm"}

    def invoke(self, *args):
        return subprocess.run([ROOT / "nebryx", "install", *args], env=self.env, cwd=self.root,
                              capture_output=True, text=True, timeout=8, stdin=subprocess.DEVNULL)

    def test_pacman(self):
        result = self.invoke("firefox", "--pacman")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Выполняется firefox\nЗагрузка firefox\nУстановка firefox\n", result.stdout)
        self.assertIn("✓  Установлено · firefox", result.stdout)
        self.assertNotIn("%", result.stdout)
        self.assertNotIn("\033", result.stdout + result.stderr)
        self.assertEqual((self.root / "log").read_text().splitlines(), [
            "pacman -Slq", "pacman -Qq", "sudo pacman -S --needed firefox", "pacman -Qq"])
        result = self.invoke("firefox", "--pacman")
        self.assertIn("Уже установлено", result.stdout)
        self.assertEqual((self.root / "log").read_text().count("sudo"), 1)

    def test_flatpak_display_name(self):
        result = self.invoke("eXample APP", "--flathub")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("✓  Установлено · org.example.Test", result.stdout)
        self.assertNotIn("pacman", (self.root / "log").read_text())

    def test_failure(self):
        self.env["FAIL"] = "1"
        result = self.invoke("firefox", "--pacman")
        self.assertEqual(result.returncode, 1)
        self.assertIn("код 7", result.stdout)
        self.assertIn("error: connection lost", result.stderr)
        self.assertNotIn("\033", result.stdout + result.stderr)
        self.assertNotIn("100%", result.stdout + result.stderr)
        self.assertFalse((self.root / "db").exists())
