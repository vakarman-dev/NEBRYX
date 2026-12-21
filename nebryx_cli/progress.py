"""Presentation and conservative recognition of manager progress messages."""
import re
import sys
import time

from .ui import clip, width

RUN = "Выполняется"
DOWNLOAD = "Загрузка"
BUILD = "Сборка пакета"
INSTALL = "Установка"
INTERVAL = 1 / 12
ANSI = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|[A-Z\\^_])")
PERCENT = re.compile(r"(?<![\d.,])(100|[1-9]?\d)\s*%")
CANCEL = re.compile(
    r"aborted by user|cancel(?:ed|led) by user|operation cancel(?:ed|led)|"
    r"прервано пользователем|операция отменена|отменено пользователем|"
    r"interrupt signal received|получен сигнал прерывания|"
    r"(?:proceed|приступить|продолжить|применить изменения|установить|install|"
    r"^\s*[^\w]*\?)"
    r"[^\n]*\[[^\]]+/[^\]]+\]\s*:?\s*(?:n|no|н|нет)\s*$", re.I)


def frame(ui, label, percent, tick):
    space = ui.columns - 1
    suffix = f"  {percent:3}%" if percent is not None else ""
    if space < 6 + len(suffix):
        return ui.paint("text", clip(label, space))
    label = clip(label, space - 6 - len(suffix))
    field = min(max(20, width(label) + 1), space - 5 - len(suffix))
    count = min(20, space - field - 2 - len(suffix))
    lead = ui.paint("text", label + " " * (field - width(label)))
    if percent == 100:
        return lead + ui.paint("ok", "[" + "━" * count + "]" + suffix)
    if percent is None:
        end = count - 1
        pos = end - abs(tick % (2 * end) - end)
        trail = ui.paint("muted", "─" * pos)
    else:
        pos = max(0, count * percent // 100 - 1)
        trail = ui.paint("accent", "━" * pos)
    return (lead + ui.paint("muted", "[") + trail + ui.paint("text", "▶")
            + ui.paint("muted", "─" * (count - pos - 1) + "]") + ui.paint("text", suffix))


class Progress:
    def __init__(self, ui, name):
        self.ui, self.name = ui, name
        self.stage = None
        self.percent = None
        self.visible = False
        self.tick = 0
        self.next_frame = 0
        self.finished = False

    def clear(self):
        if self.visible:
            sys.stdout.write("\r\033[K" if self.ui.color else "\r" + " " * self.size + "\r")
            sys.stdout.flush()
            self.visible = False

    def draw(self):
        now = time.monotonic()
        if not self.ui.tty or self.finished or now < self.next_frame:
            return
        self.clear()
        line = frame(self.ui, self.label, self.percent, self.tick)
        self.size = width(ANSI.sub("", line))
        print(line, end="", flush=True)
        self.visible = True
        self.next_frame = now + INTERVAL
        self.tick += 1

    def event(self, stage, percent=None):
        if stage != self.stage:
            self.clear()
            self.stage = stage
            self.label = stage if stage == BUILD else f"{stage} {self.name}"
            self.finished = False
            if not self.ui.tty:
                self.ui.line("text", self.label)
        if self.finished:
            return
        self.percent = percent
        if percent == 100:
            self.clear()
            if self.ui.tty:
                print(frame(self.ui, self.label, 100, 0), end="\r\n", flush=True)
            self.finished = True
        else:
            self.draw()


def recognize(line, name):
    """Only attach package-specific percentages to the requested target."""
    s = line.strip().lower().lstrip(": ").removeprefix("==> ")
    target = re.escape(name.lower())
    amount = PERCENT.search(s)
    percent = int(amount[1]) if amount else None
    if s.startswith(("retrieving packages", "получение пакетов")):
        return DOWNLOAD, None
    if s.startswith(("making package:", "создание пакета:", "сборка пакета", "starting build()",
                     "запускается build()", "начало сборки", "building package")):
        return BUILD, None
    if re.match(rf"{target}(?:-\d|\s|$)", s) and (
            amount or s.endswith(("downloading...", "загружаем..."))):
        return DOWNLOAD, percent
    if re.match(r"(downloading|загрузка)(?:\s|:|…)", s):
        if re.match(rf"(downloading|загрузка)(?:\s+{target}(?:\s|$)|[:…])", s):
            return DOWNLOAD, percent
        return DOWNLOAD, None
    if re.match(r"(?:\(\s*\d+/\s*\d+\)\s*)?(?:installing|установка)(?:\s|…|:)", s):
        if re.search(rf"(?:installing|установка)\s+{target}(?:\s|\.\.\.|$)", s):
            return INSTALL, percent
        # Flatpak may report a batch of several refs with independent counters.
        if re.match(r"(?:installing|установка)(?:\s+1/1)?(?:…|\.\.\.|:)", s):
            return INSTALL, percent
        if re.match(r"(?:installing|установка)\s+\d+/\d+…", s):
            return INSTALL, None
    return None
