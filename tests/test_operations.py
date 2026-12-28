from pathlib import Path
import subprocess
import tempfile
from unittest.mock import Mock, patch

from nebryx_cli import cli, sources
from tests.test_install import Sandbox


class Operations(Sandbox):
    def setUp(self):
        super().setUp()
        self.mutations = []
        self.cache = []
        self.exit_code = 0
        self.enterContext(patch("subprocess.Popen", side_effect=self.mutate))

    def mutate(self, args):
        return Mock(wait=Mock(return_value=self.process(args).returncode))

    def process(self, args, **kwargs):
        if isinstance(args, list):
            self.mutations.append(args)
            if args[:3] == ["sudo", "pacman", "-R"] and self.change:
                self.local.remove(args[-1])
            elif args[:2] == ["flatpak", "uninstall"] and self.change:
                self.apps[args[2]] = []
            return subprocess.CompletedProcess(args, self.exit_code)
        if args[:2] in (("pacman", "-Sup"), ("pacman", "-Q"), ("yay", "-Qua"),
                        ("flatpak", "remote-ls")) and args[-1] != "flathub":
            return subprocess.CompletedProcess(args, 0, "", "")
        if args[0] == "pacman-conf":
            return subprocess.CompletedProcess(args, 0, "", "")
        if args[0] == "paccache":
            self.assertIn("-d", args)
            return subprocess.CompletedProcess(args, 0, "".join(p + "\0" for p in self.cache), "")
        return super().process(args, **kwargs)

    def test_reference_07(self):
        self.packages = ["firefox", "package"]
        self.aur = []
        self.scenario(7, 0)
        self.assertFalse(self.commands or self.mutations)

    def test_reference_08(self):
        self.scenario(8, 0)
        self.assertIn("--dry-run", self.output)
        self.assertIn("--user", self.output)

    def test_pairs(self):
        for ru, en in cli.COMMANDS.items():
            term = ["foo"] if en in ("search", "install", "remove") else []
            self.assertEqual(cli.parse([ru, *term]), cli.parse(["nebryx", en, *term]))

    def test_search_partial(self):
        self.assertEqual(self.invoke("найти fire"), 0)
        self.assertIn("AUR        firefox-bin", self.output)
        self.assertIn("Pacman     firefox-beta", self.output)
        self.assertIn("Flathub    org.mozilla.firefox", self.output)
        self.assertFalse(self.commands or self.mutations)

    def test_remove_pacman_aur_shared(self):
        self.local.add("foo")
        self.assertEqual(self.invoke("удалить foo --aur --dry-run"), 0)
        self.assertIn("sudo pacman -R foo", self.output)
        self.assertFalse(self.mutations)
        self.assertEqual(self.invoke("удалить foo"), 0)
        self.assertEqual(self.mutations, [["sudo", "pacman", "-R", "foo"]])
        self.assertNotIn("prompt", self.log)
        self.assertNotIn("foo", self.local)

    def test_remove_ambiguous(self):
        self.local.add("firefox")
        self.apps["--user"] = ["org.mozilla.firefox\tFirefox\tflathub"]
        self.assertEqual(self.invoke("удалить firefox", ["2"]), 0)
        self.assertEqual(self.mutations, [
            ["flatpak", "uninstall", "--user", "--app", "org.mozilla.firefox"]])
        self.assertIn("firefox", self.local)

    def test_remove_scopes(self):
        for area in sources.SCOPES:
            self.apps[area] = ["org.mozilla.firefox\tFirefox\tflathub"]
        self.assertEqual(self.invoke("удалить firefox --flathub"), 130)
        self.assertFalse(self.mutations)
        self.assertEqual(self.invoke("удалить firefox --flathub --system"), 0)
        self.assertTrue(self.apps["--user"])
        self.assertFalse(self.apps["--system"])
        self.assertEqual(self.invoke("удалить firefox --user --pacman"), 2)
        self.assertEqual(self.invoke("удалить firefox --user --system"), 2)

    def test_removal_postcondition(self):
        self.change = False
        self.assertEqual(self.invoke("удалить pacman --pacman"), 1)
        self.assertIn("остался установлен", self.output)

    def test_list(self):
        self.apps["--user"] = ["org.example.Test\tTest\tflathub"]
        self.apps["--system"] = ["org.example.Other\tOther\tother"]
        self.assertEqual(self.invoke("список"), 0)
        self.assertIn("Pacman/AUR", self.output)
        self.assertIn("org.example.Test", self.output)
        self.assertIn("other --system", self.output)
        self.assertFalse(self.mutations)

    @patch("shutil.which", return_value="/usr/bin/test")
    def test_update_once(self, _):
        self.assertEqual(self.invoke("обновить", ["да"]), 0)
        self.assertEqual(self.mutations, [
            ["yay", "-Syu"], ["flatpak", "update", "--user"], ["flatpak", "update", "--system"]])

    @patch("shutil.which", side_effect=lambda exe: "/usr/bin/pacman" if exe == "pacman" else None)
    def test_update_without_yay(self, _):
        self.assertEqual(self.invoke("nebryx update", ["да"]), 0)
        self.assertEqual(self.mutations, [["sudo", "pacman", "-Syu"]])
        self.assertIn("пропущено", self.output)

    @patch("shutil.which", return_value="/usr/bin/test")
    def test_update_failure(self, _):
        self.exit_code = 1
        self.assertEqual(self.invoke("обновить", ["да"]), 1)
        self.assertEqual(self.mutations, [["yay", "-Syu"]])

    def test_clean(self):
        self.assertEqual(self.invoke("очистить"), 0)
        self.assertFalse(self.mutations)
        with tempfile.TemporaryDirectory() as folder:
            pkg = Path(folder) / "pkg-1-1-any.pkg.tar.zst"
            pkg.write_bytes(b"demo")
            self.cache.append(str(pkg))
            self.assertEqual(self.invoke("очистить", ["н"]), 130)
            self.assertIn("4 Б", self.output)
            self.assertFalse(self.mutations)
            self.assertEqual(self.invoke("очистить", ["да"]), 0)
            self.assertEqual(self.mutations, [["sudo", "paccache", "-r", "-k", "3"]])
            self.assertEqual(pkg.read_bytes(), b"demo")

    @patch("shutil.which", return_value="/usr/bin/test")
    @patch("nebryx_cli.system._arch_audit", return_value={})
    @patch("nebryx_cli.system._network", return_value="unknown")
    @patch("nebryx_cli.driver_hardware.probe", return_value="unknown")
    def test_doctor(self, *_):
        self.assertEqual(self.invoke("диагностика"), 0)
        self.assertIn("AUR RPC", self.output)
        self.assertIn("Flathub", self.output)
        self.packages = self.aur = None
        self.remotes.clear()
        self.assertEqual(self.invoke("диагностика"), 1)
        self.assertIn("Нет базы", self.output)
        self.assertIn("Нет ответа", self.output)
        self.assertIn("Не настроен Flathub", self.output)
        self.assertFalse(self.mutations or self.commands)

    def test_missing_tool(self):
        with patch.object(subprocess, "run", side_effect=FileNotFoundError):
            self.assertEqual(self.invoke("установить firefox --flathub"), 1)
            self.assertIn("Нет утилиты flatpak", self.output)
            self.assertNotIn("Пакет не найден", self.output)

    def test_narrow_help(self):
        with patch.dict("os.environ", {"COLUMNS": "28"}):
            self.assertEqual(self.invoke("помощь"), 0)
            self.assertIn("установить ПАКЕТ\n  nebryx install PACKAGE", self.output)
            self.assertTrue(all(len(line) < 28 for line in self.output.splitlines()))
