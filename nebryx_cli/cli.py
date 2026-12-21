"""NEBRYX entry point shared by all Bash command names."""
import argparse
import os
from pathlib import Path
import shlex
import sys

from . import runner
from .sources import SOURCES, Unavailable, installed, matches
from .ui import Console


COMMANDS = {
    "установить": "install", "удалить": "remove", "найти": "search",
    "обновить": "update", "очистить": "clean", "список": "list",
    "диагностика": "doctor", "помощь": "--help",
}


def install(ui, term, source, dry_run):
    found, failures = [], []
    for src in ([source] if source else SOURCES):
        ui.line("blue", f"…  Ищу в {src}…")
        try:
            hits = matches(src, term)
        except Unavailable as exc:
            failures.append(src)
            ui.line("warn", f"!  {src:<10}{exc}")
            continue
        if not hits:
            ui.line("muted", f"–  {src:<10}Пакет не найден")
        for hit in hits:
            ui.line("ok", f"✓  {src:<10}{hit.name}")
        found.extend(hits)
    ui.line()
    if failures:
        ui.line("warn", f"!  Поиск неполный. Повтори проверку {', '.join(failures)}.")
    if not found:
        if failures:
            for src in failures:
                ui.line("text", f"   установить {shlex.quote(term)} --{src.lower()}")
        else:
            ui.line("bad", f"×  Пакет {term} не найден.")
            ui.line("text", f"   Проверь имя или выполни «найти {shlex.quote(term)}».")
        return 1
    if len(found) > 1:
        hint = "   Укажи " + ", ".join(dict.fromkeys("--" + m.source.lower() for m in found)) + "."
        if sum(m.source == "Flathub" for m in found) > 1:
            ui.line("warn", "!  Уточни ID Flathub или выбери номер.")
            hint = "   Укажи полный ID и --flathub или выбери другой источник флагом."
        i = ui.choose(f"Откуда установить {term}?", [(m.source, m.name) for m in found], hint)
        if i is None:
            return 1
        target = found[i]
    else:
        target = found[0]
        if failures:
            if not sys.stdin.isatty():
                ui.line("warn", f"   Подтверди источник флагом --{target.source.lower()}.")
                return 1
            verb = "Показать команду установки" if dry_run else "Установить"
            if not ui.confirm(f"{verb} из {target.source}?"):
                raise EOFError
    args = target.install()
    if dry_run:
        ui.line("accent", "→  " + shlex.join(args))
        return 0
    if installed(target):
        label = "Flathub" if target.scope else "Pacman/AUR"
        ui.line("muted", f"–  Уже установлено · {target.name} ({label})")
        return 0
    ui.line("accent", f"→  Начинаю установку из {target.source}…")
    code = runner.run(args, ui, target.name)
    if code:
        ui.line("bad", f"×  Ошибка установки · {target.name} (код {code})")
        return 1
    if not installed(target):
        ui.line("bad", f"×  Установка не подтверждена · {target.name}")
        return 1
    ui.line("ok", f"✓  Установлено · {target.name}")
    return 0


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError("Проверь команду, имя пакета и флаги. Выполни «помощь».")


def parse(argv):
    name = Path(argv[0]).name
    args = argv[1:]
    if name in COMMANDS:
        args = [COMMANDS[name], *args]
    if not args or args in (["-h"], ["--help"], ["help"]):
        return "--help", None
    action, *rest = args
    if action == "gui":
        return action, rest
    if action not in COMMANDS.values() or action == "--help":
        raise ValueError("Неизвестная команда. Выполни «помощь».")
    parser = Parser(add_help=False, allow_abbrev=False)
    if action in ("install", "search", "remove"):
        parser.add_argument("term")
    if action in ("install", "remove"):
        group = parser.add_mutually_exclusive_group()
        for src in SOURCES:
            group.add_argument("--" + src.lower(), dest="source", action="store_const", const=src)
        parser.add_argument("--dry-run", action="store_true")
    if action == "remove":
        group = parser.add_mutually_exclusive_group()
        for scope in ("--user", "--system"):
            group.add_argument(scope, dest="scope", action="store_const", const=scope)
    options = parser.parse_args(rest)
    if hasattr(options, "term"):
        term = options.term
        if not term or term != term.strip() or term.startswith("-") or not term.isprintable():
            raise ValueError("Недопустимое имя пакета.")
    return action, options


def main(argv=None):
    ui = Console()
    action = None
    try:
        action, options = parse(sys.argv if argv is None else argv)
        if action != "--help" and os.geteuid() == 0:
            raise ValueError("Запусти NEBRYX от обычного пользователя.")
        if action == "gui":
            try:
                from nebryx_gui.app import run
            except ModuleNotFoundError as exc:
                raise Unavailable(f"Для GUI нужен пакет nebryx-gui ({exc.name}).") from exc
            return run(options)
        if action == "install":
            return install(ui, **vars(options))
        from .operations import dispatch
        return dispatch(ui, action, options)
    except (EOFError, KeyboardInterrupt):
        ui.line()
        ui.line("muted", "Установка отменена." if action == "install" else "Операция отменена.")
        return 130
    except ValueError as exc:
        ui.line("bad", f"×  {exc}")
        return 2
    except BrokenPipeError:
        with open(os.devnull, "w") as sink:
            os.dup2(sink.fileno(), sys.stdout.fileno())
        return 141
    except (Unavailable, OSError) as exc:
        ui.line("bad", f"×  {exc}")
        return 1
