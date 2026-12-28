"""Protect existing export targets and filter older journal data."""
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from nebryx_cli import cli, history
from nebryx_cli.ui import Console


class JournalExport(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, XDG_STATE_HOME=str(self.home)))
        self.enterContext(patch("sys.stdout", io.StringIO()))
        self.enterContext(patch("sys.stdin", io.StringIO()))
        self.path = self.home / "events.txt"
        self.path.write_text("before")
        self.args = ["nebryx", "history", "export", str(self.path)]

    def test_preview_cancel_and_confirm(self):
        with patch.object(Console, "confirm", return_value=False) as confirm:
            self.assertEqual(cli.main([*self.args, "--dry-run"]), 0)
            confirm.assert_not_called()
            self.assertEqual(cli.main(self.args), 130)
            confirm.assert_called_once()
            self.assertEqual(self.path.read_text(), "before")
        self.assertEqual(cli.main(self.args), 130)  # No interactive terminal
        self.assertEqual(self.path.read_text(), "before")
        with patch.object(Console, "confirm", return_value=True):
            self.assertEqual(cli.main(self.args), 0)
            self.assertEqual(self.path.read_text(), "\n")

    def test_credentials_and_package_names(self):
        for text in ("Bearer private-value", "pwd=private-value", "PASS=private-value",
                     "socks://guest:private-value@proxy", "access_token=private-value",
                     "SECRET_KEY=private-value", "Passphrase: private-value",
                     "Authorization: Basic private-value", "пароль: private-value"):
            self.assertNotIn("private-value", history.redact(text))
        changes = "install libsecret 1.0\nupgrade password-store 1 → 2"
        self.assertEqual(history.redact(changes), changes)

    def test_older_log_is_sanitized_before_show_and_export(self):
        folder = self.home / "nebryx"
        folder.mkdir()
        record = dict(id="1", status="failed", backend="APT", action="install",
                      time="now", changes="install libsecret", log="error: Bearer private-value")
        (folder / "history.json").write_text(json.dumps([record]))
        self.assertNotIn("private-value", history.history()[0]["log"])
        for suffix in (".json", ".txt"):
            path = self.home / ("export" + suffix)
            history.export_history(path)
            self.assertNotIn("private-value", path.read_text())
            self.assertIn("libsecret", path.read_text())
