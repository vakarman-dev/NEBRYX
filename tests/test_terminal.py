"""Exercise the desktop handoff with synthetic terminal and CLI executables."""
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from nebryx_cli import api, terminal
from nebryx_cli.sources import Unavailable


class TerminalTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())) / "local apps"
        self.home.mkdir()
        script = self.home / "nebryx_cli/terminal.py"
        script.parent.mkdir()
        shutil.copyfile(terminal.__file__, script)
        self.enterContext(patch.object(terminal, "__file__", str(script)))
        self.enterContext(patch.dict(os.environ, PATH=str(self.home), HOME=str(self.home)))
        self.enterContext(patch.object(terminal, "_START_TIMEOUT", 3))
        self.result = self.home / "args"
        self.program("nebryx", """
import json, os, sys
from pathlib import Path
(Path.home() / "args").write_text(json.dumps(sys.argv[1:]))
sys.exit(int(os.environ.get("TEST_EXIT", 0)))
""")

    def program(self, name, body):
        file = self.home / name
        file.write_text("#!/usr/bin/python3 -B\n" + body)
        file.chmod(0o755)

    def test_detached_terminal_returns_cli_status(self):
        self.program("x-terminal-emulator", """
import subprocess, sys
from pathlib import Path
assert sys.argv[1] == "-e"
assert len(sys.argv) == 7
assert Path(sys.argv[-1]).parent.stat().st_mode & 0o777 == 0o700
subprocess.Popen(sys.argv[2:], stdin=subprocess.DEVNULL, start_new_session=True)
""")
        args = ["backup", "restore", str(self.home / 'путь $(false); "quote".json')]
        with patch.dict(os.environ, TEST_EXIT="7"):
            self.assertEqual(terminal.launch(args), 7)
        self.assertEqual(json.loads(self.result.read_text()), args)

    def test_success_and_cancel(self):
        self.program("gnome-terminal", """
import subprocess, sys
assert sys.argv[1:3] == ["--wait", "--"]
sys.exit(subprocess.run(sys.argv[3:], stdin=subprocess.DEVNULL).returncode)
""")
        self.assertIn("OK", api.apply(["update"]))
        with patch.dict(os.environ, TEST_EXIT="130"), self.assertRaises(api.Cancelled):
            api.apply(["drivers", "install"])

    def test_no_terminal_or_unexpected_actions(self):
        with self.assertRaises(Unavailable):
            terminal.launch(["clean"])
        with self.assertRaises(ValueError):
            terminal.launch(["gui"])
        with patch("os.geteuid", return_value=0), self.assertRaises(Unavailable):
            terminal.launch(["install", "bash", "--apt"])
        self.assertFalse(self.result.exists())

    def test_failed_or_interrupted_terminal_does_not_claim_success(self):
        self.program("xterm", "raise SystemExit(1)")
        with self.assertRaises(Unavailable):
            terminal.launch(["update"])
        self.program("xterm", """
import sys
from pathlib import Path
Path(sys.argv[-1]).with_name("result").write_text("started\\n")
""")
        with self.assertRaises(Unavailable):
            terminal.launch(["update"])
        self.assertFalse(self.result.exists())


class ManagerTests(unittest.TestCase):
    def test_ctrl_c_waits_for_manager(self):
        from nebryx_cli.execution import _native
        with patch("subprocess.Popen") as popen:
            process = popen.return_value
            process.wait.side_effect = [KeyboardInterrupt, KeyboardInterrupt, 1]
            self.assertEqual(_native(["pacman", "-Syu"]), 130)
            self.assertEqual(process.wait.call_count, 3)
            process.kill.assert_not_called()
            process.terminate.assert_not_called()

    def test_verify_uses_approved_version(self):
        from nebryx_cli import cli, providers
        from nebryx_cli.models import PackageRef, Change, OperationPlan
        from unittest.mock import Mock
        target = PackageRef("demo", "demo", "APT", candidate="1")
        adapter = Mock()
        adapter.search.return_value = [target]
        adapter.info.return_value = PackageRef("demo", "demo", "APT", installed="2")
        adapter.plan_install.return_value = OperationPlan("install", "APT", ("sudo", "apt-get"),
                                                          (Change("install", "demo", new="2", requested=True),))
        with patch.object(providers, "selected", return_value=["APT"]), \
                patch.object(providers, "provider", return_value=adapter), \
                patch("nebryx_cli.runner.run", return_value=0), \
                patch("nebryx_cli.execution.lock"), patch("nebryx_cli.history.record"):
            self.assertEqual(cli.install(Mock(), "demo", "APT", False), 0)
