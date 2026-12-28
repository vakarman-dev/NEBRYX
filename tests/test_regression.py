"""Public constraints shared with NEBRYX 2."""
import subprocess
import sys
import unittest
from unittest.mock import patch

from nebryx_cli import cli, sources


class Regression(unittest.TestCase):
    def test_import_cli_without_site_or_qt(self):
        subprocess.run([sys.executable, "-B", "-S", "-c",
                        "import sys, nebryx_cli.cli; assert 'PySide6' not in sys.modules"],
                       check=True)

    def test_one_target_only(self):
        for action in ("install", "remove"):
            with self.assertRaises(ValueError):
                cli.parse(["nebryx", action, "one", "two"])

    def test_bad_remote_ids(self):
        with patch.object(sources, "read", return_value=["--unsafe\tApp"]):
            with self.assertRaises(sources.Unavailable):
                sources.flatpak_apps("--user", remote=True)

    def test_query_timeout(self):
        with patch("subprocess.run", side_effect=subprocess.TimeoutExpired("pacman", 1)):
            with self.assertRaises(sources.Unavailable):
                sources.pacman_names()
