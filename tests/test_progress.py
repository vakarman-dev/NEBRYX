import io
import os
import pty
import select
import signal
import sys
import termios
import time
import unittest
from unittest.mock import patch

from nebryx_cli import runner
from nebryx_cli.progress import ANSI, BUILD, DOWNLOAD, INSTALL, Progress, frame, recognize
from nebryx_cli.ui import Console, width
from tests.test_install import Terminal


class ProgressTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"COLUMNS": "80"}))
        self.ui = Console()
        self.ui.color = False
        self.ui.tty = True

    def test_examples(self):
        with patch.dict(os.environ, {"COLUMNS": "80"}):
            for percent, bar in [(25, "━━━━▶───────────────"), (50, "━━━━━━━━━▶──────────"),
                                 (75, "━━━━━━━━━━━━━━▶─────"), (100, "━━━━━━━━━━━━━━━━━━━━")]:
                self.assertEqual(frame(self.ui, "Загрузка firefox", percent, 0),
                                 f"Загрузка firefox    [{bar}]  {percent:3}%")

    def test_colors(self):
        self.ui.color = True
        line = frame(self.ui, "Загрузка firefox", 50, 0)
        for role, part in (("accent", "━━━━━━━━━"), ("text", "▶"), ("muted", "──────────]")):
            self.assertIn(self.ui.paint(role, part), line)
        self.assertIn(self.ui.paint("ok", "[━━━━━━━━━━━━━━━━━━━━]  100%"),
                      frame(self.ui, "Установка firefox", 100, 0))

    def test_unknown_bounce(self):
        with patch.dict(os.environ, {"COLUMNS": "80"}):
            for tick, pos in [(0, 0), (1, 1), (19, 19), (20, 18), (38, 0)]:
                line = frame(self.ui, BUILD, None, tick)
                self.assertEqual(line.split("[")[1].index("▶"), pos)
                self.assertNotIn("%", line)
                self.assertNotIn("━", line)

    def test_narrow(self):
        for columns in range(1, 65):
            with patch.dict(os.environ, {"COLUMNS": str(columns)}):
                for percent in (None, 0, 25, 100):
                    self.assertLess(width(frame(self.ui, "Установка " + "界" * 50,
                                                percent, 3)), columns)

    def test_events(self):
        for text, event in [
            ("firefox-120.0-1-x86_64   35 MiB  [###]  50%", (DOWNLOAD, 50)),
            ("(1/1) installing firefox [##] 100%", (INSTALL, 100)),
            ("( 1/11) установка firefox [#####] 25%", (INSTALL, 25)),
            ("Installing 1/1… [##] 65%", (INSTALL, 65)),
            ("==> Making package: firefox", (BUILD, None)),
            ("Получение пакетов...", (DOWNLOAD, None)),
            ("(1/3) installing firefox-beta [#] 100%", None),
            ("checking keys in keyring 100%", None),
        ]:
            self.assertEqual(recognize(text, "firefox"), event)

    def test_limit_and_stop(self):
        with patch("sys.stdout", Terminal()) as output, patch("time.monotonic") as clock:
            clock.return_value = 10
            progress = Progress(self.ui, "pkg")
            progress.event(DOWNLOAD, 50)
            for _ in range(100):
                progress.draw()
            self.assertEqual(output.getvalue().count("▶"), 1)
            clock.return_value = 11
            progress.event(DOWNLOAD, 100)
            progress.event(INSTALL, 25)
            progress.clear()
            self.assertEqual(output.getvalue().count("100%"), 1)
            self.assertIn("Установка pkg", output.getvalue())

    def test_prompt_and_cancellation(self):
        with patch("sys.stdout", Terminal()) as out:
            relay = runner.Output(self.ui, "test")
            relay.feed(b"\rDownloading test 25%\r")
            relay.feed(b"Password: ")
            before = out.getvalue()
            for _ in range(5):
                relay.idle()
            self.assertTrue(before.endswith("Password: "))
            self.assertEqual(out.getvalue(), before)
            relay.feed(b"\r\nProceed? [Y/n] n\r\n")
            relay.close()
            self.assertTrue(relay.cancelled)
            self.assertNotIn("100%", out.getvalue())

    def test_optional_prompts_and_split_ansi(self):
        with patch("sys.stdout", Terminal()) as output:
            relay = runner.Output(self.ui, "test")
            relay.feed(b"Edit PKGBUILD? [Y/n] n\r\n")
            relay.feed(b"\x1b[3")
            relay.feed(b"1mNotice\x1b[0m\r\n")
            relay.feed(b"\r(1/1) installing test 100%\r\n")
            relay.close()
            self.assertFalse(relay.cancelled)
            self.assertIn("Notice", output.getvalue())
            self.assertIn("Установка test", output.getvalue())
            self.assertNotIn("\033", output.getvalue())

    def test_manager_error_is_preserved(self):
        with patch("sys.stdout", Terminal()) as out:
            relay = runner.Output(self.ui, "test")
            relay.feed(b"\rDownloading test 25%\r")
            relay.feed(b"error: download failed\r\n")
            before = out.getvalue()
            with patch("time.monotonic", return_value=10**10):
                relay.idle()
            self.assertEqual(out.getvalue(), before)
            relay.close()
        self.assertIn("error: download failed", out.getvalue())
        self.assertNotIn("100%", out.getvalue())

    def test_pipe(self):
        self.ui.tty = False
        with patch("sys.stdout", io.StringIO()) as out, patch("sys.stderr", io.StringIO()) as err:
            ret = runner.run([sys.executable, "-c",
                              "print('Downloading test 25%\\rDownloading test 75%\\nerror');exit(9)"],
                             self.ui, "test")
        self.assertEqual(ret, 9)
        self.assertEqual(out.getvalue(), "Выполняется test\nЗагрузка test\n")
        self.assertIn("error", err.getvalue())
        self.assertNotIn("100%", out.getvalue())


class TerminalIntegration(unittest.TestCase):
    def run_pty(self, answer, columns=80):
        # Both ends are synthetic. No sudo, real passwords or package operations.
        pid, fd = pty.fork()
        if pid == 0:
            try:
                termios.tcsetwinsize(0, (25, columns))
                os.environ.pop("COLUMNS", None)
                os.environ["TERM"] = "xterm"
                os.environ.pop("NO_COLOR", None)
                ui = Console()
                before = termios.tcgetattr(0)
                program = """
import getpass, time
password = getpass.getpass('Password: ')
assert password == 'test123'
print('Downloading pkg 25%', end='\\r', flush=True)
time.sleep(.12)
print('Downloading pkg 100%')
value = input('Proceed? [Y/n] ')
if value != 'y':
    raise SystemExit(1)
print('(1/1) installing pkg 100%')
"""
                try:
                    code = runner.run([sys.executable, "-c", program], ui, "pkg")
                except KeyboardInterrupt:
                    code = 130
                assert termios.tcgetattr(0) == before
                os._exit(code)
            except BaseException:
                import traceback
                traceback.print_exc()
                os._exit(99)
        chunks = b""
        sent = set()
        deadline = time.monotonic() + 6
        try:
            while time.monotonic() < deadline:
                if not select.select([fd], [], [], .1)[0]:
                    continue
                try:
                    data = os.read(fd, 8192)
                except OSError:
                    break
                if not data:
                    break
                chunks += data
                for prompt, response in [(b"Password: ", b"test123\n"), (b"[Y/n] ", answer)]:
                    if prompt in chunks and prompt not in sent:
                        sent.add(prompt)
                        os.write(fd, response)
            else:
                os.kill(pid, signal.SIGKILL)
                self.fail("Завис псевдотерминал")
        finally:
            os.close(fd)
            _, status = os.waitpid(pid, 0)
        text = ANSI.sub("", chunks.decode(errors="replace"))
        self.assertNotIn("test123", text)
        self.assertIn("Password: ", text)
        self.assertIn("Загрузка pkg" if columns == 80 else "Загрузка", text)
        self.assertIn("Proceed? [Y/n]", text)
        return os.waitstatus_to_exitcode(status), text

    def test_terminal_success(self):
        code, text = self.run_pty(b"y\n")
        self.assertEqual(code, 0, text)
        self.assertIn("Установка pkg", text)
        self.assertEqual(text.count("100%"), 2, text)

    def test_terminal_decline(self):
        code, text = self.run_pty(b"n\n")
        self.assertEqual(code, 130, text)
        self.assertNotIn("Установка pkg", text)

    def test_terminal_interrupt(self):
        code, text = self.run_pty(b"\x03")
        self.assertEqual(code, 130, text)
        self.assertNotIn("Установка pkg", text)

    def test_terminal_narrow(self):
        code, text = self.run_pty(b"y\n", columns=24)
        self.assertEqual(code, 0, text)
        completed = [line for line in text.splitlines() if "100%" in line]
        self.assertEqual(len(completed), 2, text)
        for line in completed:
            self.assertLess(width(line), 24)
            self.assertIn("…", line)
