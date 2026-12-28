from contextlib import ExitStack
import io
import json
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from nebryx_cli import cli, sources
from nebryx_cli.progress import ANSI
from nebryx_cli.ui import Console


ASSETS = Path(__file__).resolve().parents[1] / "assets"
SCENARIOS = json.loads((ASSETS / "screens.json").read_text())


class Terminal(io.StringIO):
    def isatty(self):
        return True


class Sandbox(unittest.TestCase):
    def setUp(self):
        self.log = []
        self.local = {"pacman"}
        self.packages = ["firefox", "firefox-bin", "firefox-beta"]
        self.aur = ["firefox-bin"]
        self.remote = ["org.mozilla.firefox\tFirefox"]
        self.apps = {"--user": [], "--system": []}
        self.remotes = {"--user", "--system"}
        self.code = 0
        self.change = True
        self.answers = []
        self.stdout = Terminal()
        stack = ExitStack()
        self.addCleanup(stack.close)
        for obj, attr, mock in [
            (sys, "stdin", Terminal()), (sys, "stdout", self.stdout),
            (cli.os, "geteuid", lambda: 1000),
            (sources.subprocess, "run", self.process), (sources, "urlopen", self.rpc),
            (cli.runner, "run", self.manager), (subprocess, "Popen", self.unexpected),
        ]:
            stack.enter_context(patch.object(obj, attr, mock))
        # Simulate the same Arch workstation on every CI host and isolate its state.
        home = stack.enter_context(tempfile.TemporaryDirectory())
        stack.enter_context(patch.dict("os.environ", {"XDG_STATE_HOME": home, "XDG_CONFIG_HOME": home}))
        stack.enter_context(patch("platform.freedesktop_os_release", return_value={"ID": "arch"}))
        stack.enter_context(patch("shutil.which", return_value="/usr/bin/test"))
        stack.enter_context(patch("builtins.input", self.prompt))
        stack.enter_context(patch.dict("os.environ", {"TERM": "xterm-256color", "COLUMNS": "80"}))
        cli.os.environ.pop("NO_COLOR", None)

    def unexpected(self, *args, **kwargs):
        self.fail(f"Непредвиденный процесс {args}")

    def prompt(self, text):
        print(text)
        self.log.append("prompt")
        if not self.answers:
            raise EOFError
        value = self.answers.pop(0)
        if isinstance(value, BaseException):
            raise value
        return value

    def rpc(self, url, timeout):
        self.log.append("AUR")
        self.assertIn("https://aur.archlinux.org/rpc/v5/", url)
        self.assertGreater(timeout, 0)
        if self.aur is None:
            raise TimeoutError
        return io.BytesIO(json.dumps({"results": [{"Name": x} for x in self.aur]}).encode())

    def process(self, args, **kwargs):
        if args == ("pacman", "-Slq"):
            self.log.append("Pacman")
            if self.packages is None:
                return subprocess.CompletedProcess(args, 0, "firefox", "Нет базы extra")
            rows = self.packages
        elif args == ("pacman", "-Qq"):
            rows = sorted(self.local)
        elif args[0] == "flatpak":
            scope = args[2]
            if args[1] == "remotes":
                rows = ["flathub"] if scope in self.remotes else []
            elif args[1] == "remote-ls":
                self.log.append("Flathub")
                self.assertEqual(args[-1], "flathub")
                rows = self.remote
            elif args[1] == "list":
                rows = self.apps[scope]
            else:
                self.fail(args)
        else:
            self.fail(args)
        return subprocess.CompletedProcess(args, 0, "\n".join(rows), "")

    def manager(self, args, ui, name):
        self.log.append(args)
        if self.change and self.code == 0:
            if args[0] == "flatpak":
                self.apps[args[2]].append(f"{name}\tApp\tflathub")
            else:
                self.local.add(name)
        return self.code

    def invoke(self, command, answers=()):
        self.answers = list(answers)
        self.log.clear()
        self.stdout.seek(0)
        self.stdout.truncate()
        return cli.main(shlex.split(command))

    @property
    def output(self):
        return ANSI.sub("", self.stdout.getvalue())

    @property
    def commands(self):
        return [v for v in self.log if isinstance(v, list)]

    def scenario(self, number, expected):
        case = SCENARIOS[number - 1]
        self.assertEqual(self.invoke(case["command"]), expected)
        ui = Console()
        actual = self.stdout.getvalue().splitlines()
        reference = (ASSETS / f"{number:02}.ans").read_text().splitlines()[2:]
        expected_lines = [ui.paint(*line.split("|", 1)) if line else "" for line in case["lines"]]
        self.assertEqual(expected_lines, reference[:len(expected_lines)])
        reference = [s for s in reference if "[вывод " not in s]
        self.assertEqual(actual[:len(reference)], reference)
        self.assertNotIn("[вывод ", self.output)
        self.assertNotIn("~ ❯", self.output)


class Installation(Sandbox):
    def test_reference_01(self):
        self.scenario(1, 130)

    def test_reference_02(self):
        self.packages = self.aur = ["demoapp"]
        self.remote = ["org.example.DemoApp\tDemoApp"]
        self.scenario(2, 130)

    def test_reference_03(self):
        self.remote = ["org.example.DemoApp\tDemoApp"]
        self.scenario(3, 0)

    def test_reference_04(self):
        self.scenario(4, 0)

    def test_reference_05(self):
        self.scenario(5, 1)

    def test_reference_06(self):
        self.aur = None
        self.scenario(6, 1)

    def test_pacman_hit_still_checks_every_source_before_choice(self):
        self.assertEqual(self.invoke("установить firefox", ["", "3", "x", "2"]), 0)
        self.assertEqual(self.log, ["Pacman", "AUR", "Flathub", "prompt", "prompt",
                                    "prompt", "prompt",
                                    ["flatpak", "install", "--user", "flathub", "org.mozilla.firefox"]])

    def test_flags(self):
        self.aur = ["firefox"]
        for src, cmd in zip(sources.SOURCES, [
            "sudo pacman -S --needed firefox",
            "yay -S --aur --needed firefox",
            "flatpak install --user flathub org.mozilla.firefox",
        ]):
            with self.subTest(source=src):
                self.assertEqual(self.invoke(f"nebryx install FIREFOX --{src.lower()} --dry-run"), 0)
                self.assertEqual(self.log, [src])
                self.assertIn(cmd, self.output)
                self.assertNotIn("▶", self.output)

    def test_missing_result_does_not_switch_source(self):
        self.assertEqual(self.invoke("установить firefox --aur"), 1)
        self.assertEqual(self.log, ["AUR"])

    def test_match_exact_id_precedes_title(self):
        self.remote.append("org.other.App\torg.mozilla.firefox")
        self.assertEqual(self.invoke("установить ORG.MOZILLA.FIREFOX"), 0)
        self.assertEqual(self.commands[0][-1], "org.mozilla.firefox")

    def test_ambiguous_titles(self):
        self.remote.append("org.other.App\tFIREFOX")
        self.assertEqual(self.invoke("установить firefox --flathub"), 130)
        self.assertIn("Уточни ID", self.output)
        self.assertEqual(self.commands, [])

    def test_flatpak_fallback(self):
        self.remotes.remove("--user")
        self.assertEqual(self.invoke("установить firefox --flathub"), 0)
        self.assertEqual(self.commands[0][2], "--system")
        self.remotes.clear()
        self.assertEqual(self.invoke("установить firefox --flathub"), 1)
        self.assertIn("Не настроен Flathub", self.output)

    def test_non_interactive(self):
        with patch("sys.stdin", io.StringIO("1\n")):
            self.assertEqual(self.invoke("установить firefox"), 1)
            self.assertIn("--pacman, --flathub", self.output)
            self.assertFalse(self.commands)

    def test_aur_requires_interactive_review(self):
        with patch("sys.stdin", io.StringIO("y\n")):
            self.assertEqual(self.invoke("установить firefox-bin --aur"), 1)
            self.assertIn("PKGBUILD", self.output)
            self.assertFalse(self.commands)
            self.assertEqual(self.invoke("установить firefox-bin --aur --dry-run"), 0)

    def test_cancellation(self):
        for answers in ([], [KeyboardInterrupt()]):
            self.assertEqual(self.invoke("установить firefox", answers), 130)
            self.assertFalse(self.commands)
            self.assertIn("Установка отменена.", self.output)

    def test_incomplete(self):
        self.packages = None
        self.assertEqual(self.invoke("установить firefox", ["нет"]), 130)
        self.assertIn("Нет базы extra", self.output)
        self.assertFalse(self.commands)
        self.assertEqual(self.invoke("установить firefox", ["д"]), 0)
        self.assertEqual(self.log[:4], ["Pacman", "AUR", "Flathub", "prompt"])

    def test_incomplete_multiple(self):
        self.aur = None
        self.assertEqual(self.invoke("установить firefox", ["1"]), 0)
        self.assertEqual(self.log.count("prompt"), 1)

    def test_no_package_substitution(self):
        self.packages = ["firefox-bin", "firefox-beta"]
        self.remote = ["org.mozilla.FirefoxBeta\tFirefox Beta"]
        self.assertEqual(self.invoke("установить firefox"), 1)
        self.assertFalse(self.commands)

    def test_error_no_fallback(self):
        self.code = 9
        self.assertEqual(self.invoke("установить firefox", ["1"]), 1)
        self.assertEqual(len(self.commands), 1)
        self.assertIn("код 9", self.output)
        self.assertNotIn("Установлено", self.output)

    def test_postcondition(self):
        self.change = False
        self.assertEqual(self.invoke("установить firefox --pacman"), 1)
        self.assertIn("не подтверждена", self.output)
        self.local.add("firefox")
        self.assertEqual(self.invoke("установить firefox --pacman"), 0)
        self.assertIn("Уже установлено", self.output)
        self.assertFalse(self.commands)

    def test_invalid_args(self):
        for args in ["--aur --pacman firefox", "-- --evil", "'abc\nxyz'", "''",
                     "'\x1b[31mfoo'", "firefox --pac", "firefox another"]:
            self.assertEqual(self.invoke("установить " + args), 2)
            self.assertFalse(self.log)
        with patch("os.geteuid", return_value=0):
            self.assertEqual(self.invoke("установить firefox"), 2)
            self.assertFalse(self.log)

    def test_color(self):
        with patch.dict("os.environ", {"NO_COLOR": ""}):
            self.invoke("установить firefox --pacman --dry-run")
            self.assertNotIn("\x1b", self.stdout.getvalue())
        with patch("sys.stdout", io.StringIO()) as out:
            self.invoke("установить firefox --pacman --dry-run")
            self.assertNotIn("\x1b", out.getvalue())

    def test_narrow_selection(self):
        with patch.dict("os.environ", {"COLUMNS": "22"}):
            self.assertEqual(self.invoke("установить firefox --dry-run", ["2"]), 0)
            self.assertIn("org.mozilla.firefox", self.output)
            self.assertIn("flathub", self.output)

    def test_unavailable_in_dry_run(self):
        self.aur = None
        self.packages = ["other"]
        self.assertEqual(self.invoke("установить firefox --dry-run", ["да"]), 0)
        self.assertIn("Показать команду", self.output)
        self.assertFalse(self.commands)

    def test_failed_noninteractive(self):
        self.aur = None
        self.packages = ["other"]
        with patch("sys.stdin", io.StringIO("y")):
            self.assertEqual(self.invoke("установить firefox"), 1)
            self.assertIn("--flathub", self.output)
            self.assertFalse(self.commands)

    def test_unusable_rpc_data(self):
        with patch.object(sources, "urlopen", return_value=io.BytesIO(b'{"results": {}}')):
            self.assertEqual(self.invoke("установить firefox --aur"), 1)
            self.assertIn("Некорректный ответ AUR", self.output)
            self.assertNotIn("Пакет не найден", self.output)

    def test_wrong_flatpak_origin(self):
        self.apps["--user"] = ["org.mozilla.firefox\tFirefox\tother"]
        self.assertEqual(self.invoke("установить firefox --flathub"), 1)
        self.assertIn("из other", self.output)
        self.assertFalse(self.commands)
