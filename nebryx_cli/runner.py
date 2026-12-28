"""Run an interactive manager in a foreground PTY, including sudo and editors."""
import codecs
import errno
import os
import pty
import re
import select
import signal
import subprocess
import sys
import termios
import tty

from .progress import ANSI, CANCEL, INTERVAL, Progress, RUN, recognize


class Output:
    def __init__(self, ui, name):
        self.progress = Progress(ui, name)
        self.decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self.tail = ""
        self.escape = ""
        self.at_start = True
        self.can_draw = True
        self.editor = False
        self.cancelled = False
        self.failed = False
        self.progress.event(RUN)

    def feed(self, data, final=False):
        text = self.escape + self.decoder.decode(data, final)
        self.escape = ""
        # A read may end between ESC and the final byte of a colour sequence.
        esc = text.rfind("\033")
        if esc >= 0 and not final and re.fullmatch(
                r"\033(?:\[[0-?]*[ -/]*|\][^\x07\x1b]{0,4096})?", text[esc:]):
            self.escape, text = text[esc:], text[:esc]
        for part in re.findall(r"[^\r\n]*(?:\r\n?|\n|$)", text):
            if not part or (part == "\r" and self.at_start):
                continue
            full = self.tail + part
            self.tail = "" if part.endswith(("\r", "\n")) else full[-8192:]
            clean = ANSI.sub("", full).strip()
            was_editor = self.editor
            if "\033[?1049h" in full:
                self.editor = True
            if "\033[?1049l" in full:
                self.editor = False
            if not self.editor and CANCEL.search(clean):
                self.cancelled = True
            if not self.editor and clean.lower().startswith(("error:", "ошибка:", "fatal:")):
                self.failed = True
                # Only keep bounded diagnostic lines, never prompts or keystrokes.
                if hasattr(self.progress.ui, "messages"):
                    messages = self.progress.ui.messages
                    messages.append(clean[:512])
                    del messages[:-8]
            event = None
            if not (self.editor or self.cancelled or self.failed):
                event = recognize(clean, self.progress.name)
            # Do not draw on a partially printed line or inside a terminal editor.
            if self.at_start and event and event[1] is not None:
                self.progress.event(*event)
                self.can_draw = True
                self.tail = ""
                continue
            self.progress.clear()
            out = sys.stdout if self.progress.ui.tty else sys.stderr
            if not self.progress.ui.tty or not (was_editor or self.editor or self.progress.ui.color):
                part = ANSI.sub("", part)
            out.write(part)
            out.flush()
            self.at_start = part.endswith(("\n", "\r"))
            self.can_draw = part.endswith("\n")
            if self.can_draw and event:
                self.progress.event(*event)

    def idle(self):
        if self.can_draw and self.at_start and not (self.editor or self.cancelled or self.failed):
            self.progress.draw()

    def close(self):
        self.feed(b"", final=True)
        self.progress.clear()
        if not self.at_start and self.progress.ui.tty:
            print(flush=True)


def _write(fd, data):
    while data:
        data = data[os.write(fd, data):]


def _interactive(args, output):
    stdin = sys.stdin.fileno()
    saved = termios.tcgetattr(stdin)
    pid, master = pty.fork()
    if pid == 0:
        try:
            termios.tcsetattr(0, termios.TCSANOW, saved)
            os.execvp(args[0], args)
        except OSError as exc:
            os.write(2, f"{exc}\n".encode())
            os._exit(127)

    def resize(*_):
        termios.tcsetwinsize(master, termios.tcgetwinsize(stdin))

    def terminate(*_):
        raise KeyboardInterrupt

    previous = {sig: signal.signal(sig, handler) for sig, handler in (
        (signal.SIGWINCH, resize), (signal.SIGHUP, terminate), (signal.SIGTERM, terminate))}
    try:
        resize()
        tty.setraw(stdin, termios.TCSANOW)
        while True:
            ready, _, _ = select.select([master, stdin], [], [], INTERVAL)
            if master in ready:
                try:
                    data = os.read(master, 16384)
                except OSError as exc:
                    if exc.errno == errno.EIO:  # Linux signals PTY EOF with EIO
                        break
                    raise
                if not data:
                    break
                output.feed(data)
            if stdin in ready:
                data = os.read(stdin, 4096)
                if not data:
                    raise EOFError
                output.progress.clear()
                output.can_draw = False
                _write(master, data)
            if not ready:
                output.idle()
    finally:
        try:
            termios.tcsetattr(stdin, termios.TCSADRAIN, saved)
        finally:
            for sig, handler in previous.items():
                signal.signal(sig, handler)
            os.close(master)
            _, status = os.waitpid(pid, 0)
    return os.waitstatus_to_exitcode(status)


def run(args, ui, name):
    output = Output(ui, name)
    try:
        if ui.tty and sys.stdin.isatty():
            code = _interactive(args, output)
        else:
            with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as proc:
                while data := proc.stdout.read1(16384):
                    output.feed(data)
                code = proc.wait()
    finally:
        output.close()
    if code in (-signal.SIGINT, 130) or output.cancelled:
        raise KeyboardInterrupt
    return code
