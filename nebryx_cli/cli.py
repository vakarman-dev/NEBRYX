"""NEBRYX entry point shared by all Bash command names."""
import argparse
import os
from pathlib import Path
import shlex
import sys

from . import __version__, platform, providers, runner
from .execution import perform
from .config import settings
from .sources import Match, SOURCES, Unavailable, installed
from .ui import Console


COMMANDS = {
    "установить": "install", "удалить": "remove", "найти": "search",
    "обновить": "update", "очистить": "clean", "список": "list",
    "диагностика": "doctor", "помощь": "--help", "версия": "--version",
    "драйверы": "drivers", "история": "history", "резервная-копия": "backup",
}


def install(ui, term, source, dry_run, scope=None):
    found, failures = [], []
    for src in providers.selected(source, scope):
        ui.line("blue", f"…  Ищу в {src}…")
        try:
            area = (scope or settings()["scope"]) if src == "Flathub" else ""
            hits = providers.provider(src, area).search(term)
        except Unavailable as exc:
            failures.append(src)
            ui.line("warn", f"!  {src:<10}{exc}")
            continue
        if not hits:
            ui.line("muted", f"–  {src:<10}Пакет не найден")
        for hit in hits:
            ui.line("ok", f"✓  {src:<10}{hit.id}")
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
        i = ui.choose(f"Откуда установить {term}?", [(m.source, m.id) for m in found], hint)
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
    adapter = providers.provider(target.source, target.scope)
    plan = adapter.plan_install(target.id)
    if target.source == "APT":
        def verify_apt():
            expected = next((change.new for change in plan.changes if change.requested), None)
            if not expected or adapter.info(target.id).installed != expected:
                raise Unavailable(f"Установка не подтверждена · {target.id}")
        return perform(ui, [plan], dry_run, name=target.id, verify=verify_apt,
                       refresh=lambda: [adapter.plan_install(target.id)])
    if target.source == "AUR" and not dry_run and not sys.stdin.isatty():
        raise Unavailable("Для установки AUR нужен терминал. Проверь сторонний код и PKGBUILD.")
    match = Match(target.source, target.id, target.scope)
    if not dry_run:
        if installed(match):
            label = "Flathub" if target.scope else "Pacman/AUR"
            ui.line("muted", f"–  Уже установлено · {target.id} ({label})")
            return 0
        ui.line("accent", f"→  Начинаю установку из {target.source}…")

    def verify():
        if not installed(match):
            raise Unavailable(f"Установка не подтверждена · {target.id}")

    code = perform(ui, [plan], dry_run, name=target.id, confirm=False, verify=verify)
    if not code and not dry_run:
        ui.line("ok", f"✓  Установлено · {target.id}")
    return code


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError("Проверь команду, имя пакета и флаги. Выполни «помощь».")


def parse(argv):
    name = Path(argv[0]).name
    args = argv[1:]
    if name in COMMANDS:
        args = [COMMANDS[name], *args]
    if not args:
        return "--help", None
    action, *rest = args
    action = COMMANDS.get(action, action)
    if not rest and action in ("-h", "--help", "help"):
        return "--help", None
    if not rest and action in ("-V", "--version", "version"):
        return "--version", None
    if action == "gui":
        return action, rest
    if action not in {*COMMANDS.values(), "install-deb", "refresh", "full-upgrade"} or action.startswith("-"):
        raise ValueError("Неизвестная команда. Выполни «помощь».")
    parser = Parser(add_help=False, allow_abbrev=False)
    if action in ("install", "search", "remove"):
        parser.add_argument("term")
    if action in ("install", "search", "list", "remove", "update", "clean"):
        group = parser.add_mutually_exclusive_group()
        for src in (*SOURCES, "APT"):
            group.add_argument("--" + src.lower(), dest="source", action="store_const", const=src)
        if action != "clean":
            group = parser.add_mutually_exclusive_group()
            for scope in ("--user", "--system"):
                group.add_argument(scope, dest="scope", action="store_const", const=scope)
    if action == "install-deb":
        parser.add_argument("path")
    if action in ("drivers", "history", "backup"):
        translations = {"найти": "detect", "список": "list", "статус": "status",
                        "установить": "install", "показать": "show", "экспорт": "export",
                        "пакеты": "export-packages", "настройки": "export-config",
                        "проверить": "preview", "восстановить": "restore", "снимки": "snapshots"}
        choices, default = {
            "drivers": (("list", "detect", "status", "install"), "status"),
            "history": (("list", "show", "export"), "list"),
            "backup": (("export-packages", "export-config", "preview", "restore", "snapshots"), "snapshots")
        }[action]
        if rest:
            rest[0] = translations.get(rest[0], rest[0])
        parser.add_argument("command", choices=choices, nargs="?", default=default)
        if action == "drivers":
            parser.add_argument("--pci", default="")
            for flag in ("vulkan", "multilib", "firmware"):
                parser.add_argument("--" + flag, action="store_true")
        else:
            parser.add_argument("path", nargs="?")
    if action not in ("search", "list", "doctor"):
        parser.add_argument("--dry-run", action="store_true")
    options = parser.parse_args(rest)
    if action in ("history", "backup"):
        if options.command in ("show", "export", "preview", "restore") and not options.path:
            raise ValueError("Укажи ID или путь к файлу.")
        if options.command in ("list", "snapshots") and options.path:
            raise ValueError("Лишний аргумент.")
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
        if action == "--version":
            ui.line("text", f"NEBRYX {__version__}")
            return 0
        if action != "--help" and os.geteuid() == 0:
            raise ValueError("Запусти NEBRYX от обычного пользователя.")
        if action == "gui":
            try:
                from nebryx_gui.app import run
            except ModuleNotFoundError as exc:
                raise Unavailable(f"Для GUI нужен пакет nebryx-gui ({exc.name}).") from exc
            return run(options)
        if action in ("install", "remove", "search", "update", "list", "doctor", "clean"):
            if not platform.detect().native:
                ui.line("warn", "! Системный менеджер не поддерживается или недоступен.")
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
