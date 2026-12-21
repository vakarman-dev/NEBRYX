import json
import os
import re
from pathlib import Path
import shutil
import sys
import textwrap
import unicodedata


def printable(value):
    return "".join(ch if ch.isprintable() else " " for ch in value)


def width(text):
    return sum(0 if unicodedata.combining(ch) else
               2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in text)


def clip(text, limit):
    if limit <= 0:
        return ""
    if width(text) <= limit:
        return text
    size = 0
    for i, ch in enumerate(text):
        size += width(ch)
        if size >= limit:
            return text[:i] + "…"
    return text


class Console:
    def __init__(self):
        theme = Path(__file__).resolve().parents[1] / "assets/theme.json"
        colors = json.loads(theme.read_text(encoding="utf-8"))
        self.codes = {key: ";".join(map(str, bytes.fromhex(value[1:])))
                      for key, value in colors.items() if key != "bg"}
        self.tty = sys.stdout.isatty() and os.getenv("TERM") != "dumb"
        self.color = self.tty and "NO_COLOR" not in os.environ

    @property
    def columns(self):
        return shutil.get_terminal_size().columns

    def paint(self, role, text):
        if not self.color or not text:
            return text
        return f"\033[38;2;{self.codes[role]}m{text}\033[0m"

    def line(self, role="text", text=""):
        text = printable(text)
        if self.tty and text and not text.startswith("→  "):
            columns = max(1, self.columns - 1)
            if width(text) > columns:
                # Keep long IDs intact for copying. The terminal wraps a single long word.
                text = re.sub(r" {2,}", " ", text.lstrip(), count=1)
                text = textwrap.fill(text, columns, break_long_words=False, break_on_hyphens=False)
        print(self.paint(role, text), flush=True)

    def ask(self, text):
        if not sys.stdin.isatty():
            raise EOFError
        return input(self.paint("warn", printable(text))).strip()

    def confirm(self, text):
        return self.ask(text + " [д/Н] ❯ ").lower() in {"д", "да", "y", "yes"}

    def choose(self, question, rows, hint):
        self.line("text", question)
        for i, (source, name) in enumerate(rows, 1):
            self.line("accent", f"  {i}   {source:<10}{name}")
        self.line()
        if not sys.stdin.isatty():
            self.line("warn", hint)
            return None
        numbers = {str(i + 1): i for i in range(len(rows))}
        while True:
            answer = self.ask(f"Источник [1–{len(rows)}] ❯ ")
            if answer in numbers:
                return numbers[answer]
