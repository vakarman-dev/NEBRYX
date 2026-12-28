"""Queries and maintenance commands outside the installation path."""
from dataclasses import replace
from pathlib import Path
import shlex
import sys

from . import history, platform, providers
from .execution import perform
from .sources import Unavailable


def help_text(ui):
    narrow = ui.tty and ui.columns < 48
    for ru, en in [
        ("установить ПАКЕТ", "install PACKAGE"), ("удалить ПАКЕТ", "remove PACKAGE"),
        ("найти СЛОВО", "search TERM"), ("обновить", "update"), ("очистить", "clean"),
        ("список", "list"), ("диагностика", "doctor"), ("помощь", "--help"),
    ]:
        if narrow:
            ui.line("text", ru)
            ui.line("muted", f"  nebryx {en}")
        else:
            ui.line("text", f"   {ru:<21}nebryx {en}")
    ui.line()
    ui.line("accent", "--pacman --aur --flathub" if narrow else "   --pacman    --aur    --flathub")
    ui.line("text", "   --dry-run   Показать команду установки или удаления.")
    ui.line("text", "   При удалении Pacman и AUR используют общую базу.")
    ui.line("text", "   --user / --system   Область удаления Flatpak.")
    ui.line("text", "   nebryx gui   Графический интерфейс (nebryx-gui)")
    for line in (
        "--apt · Debian / Velune", "install-deb PATH · локальный DEB",
        "refresh · индексы APT", "full-upgrade · расширенный план APT", "update / clean [--dry-run]",
        "drivers detect | list | status | install [--pci ADDRESS] [--dry-run]",
        "drivers status [--firmware] [--vulkan] [--multilib]",
        "драйверы найти | список | статус | установить",
        "history list | show ID | export FILE.json или FILE.txt",
        "история список | показать ID | экспорт ФАЙЛ",
        "backup export-packages | export-config [FILE]",
        "backup snapshots | preview FILE | restore FILE [--dry-run]",
        "резервная-копия пакеты | настройки | проверить ФАЙЛ | восстановить ФАЙЛ",
        "версия · nebryx --version",
    ):
        ui.line("text", "   " + line)
    return 0


def search(ui, term, source, scope):
    hits, errors = providers.search(term, source, scope)
    ui.line("accent", "   ИСТОЧНИК   ПАКЕТ")
    for item in hits:
        ui.line("text", f"   {item.source:<11}{item.id}")
    for error in errors:
        ui.line("warn", f"!  {error}")
    ui.line()
    if any(item.id.casefold() == term.casefold() for item in hits):
        ui.line("muted", f"   Для установки выполни «установить {shlex.quote(term)}».")
    elif hits:
        ui.line("muted", "   Для установки укажи точное имя или ID из списка.")
    if errors:
        ui.line("warn", "!  Поиск неполный.")
    elif not hits:
        ui.line("bad", f"×  Пакет {term} не найден.")
    return int(bool(errors) or not hits)


def display(item):
    if item.scope:
        label = "Flathub" if item.origin == "flathub" else item.origin or "Flatpak"
        return f"{label} {item.scope}"
    return "Pacman/AUR" if item.source in ("Pacman", "AUR") else item.source


def list_packages(ui, source, scope):
    entries, errors = providers.installed(source, scope)
    ui.line("accent", "   ИСТОЧНИК          ПАКЕТ")
    for item in entries:
        ui.line("text", f"   {display(item):<17}  {item.id} {item.installed}".rstrip())
    for error in errors:
        ui.line("warn", f"!  {error}")
    return int(bool(errors))


def remove(ui, term, source, scope, dry_run):
    entries, errors = providers.installed(source, scope)
    for error in errors:
        ui.line("warn", f"!  {error}")
    key = term.casefold()
    ids = {i for i in entries if i.id.casefold() == key or
           (i.source == "APT" and i.id.partition(":")[0] == key)}
    if not any(i.scope for i in ids):
        ids.update(i for i in entries if i.scope and i.name.casefold() == key)
    options = sorted(ids, key=lambda i: (bool(i.scope), i.id, i.scope))
    if not options:
        ui.line("warn" if errors else "bad", "!  Проверка неполная." if errors
                else f"×  Пакет {term} не установлен.")
        return 1
    if len(options) > 1:
        rows = [(display(i) + "  ", i.id) for i in options]
        idx = ui.choose(f"Откуда удалить {term}?", rows,
                        "   Укажи источник, точный ID и при необходимости --user или --system.")
        if idx is None:
            return 1
        target = options[idx]
    else:
        target = options[0]
        if errors and not dry_run:
            if not sys.stdin.isatty():
                ui.line("warn", "   Уточни источник флагом.")
                return 1
            if not ui.confirm(f"Проверка неполная. Удалить из {display(target)}?"):
                raise EOFError
    adapter = providers.provider(target.source, target.scope)

    def verify():
        if any(ref.id == target.id for ref in adapter.list()):
            raise Unavailable(f"Пакет остался установлен · {target.id}")

    def resolve():
        return [adapter.plan_remove(target.id)]

    apt = target.source == "APT"
    code = perform(ui, resolve(), dry_run, confirm=apt, verify=verify, refresh=resolve if apt else None)
    if not code and not dry_run:
        ui.line("ok", f"✓  Удалено · {target.id}")
    return code


def update(ui, source, scope, dry_run):
    def resolve():
        return providers.updates(source, scope)
    return perform(ui, resolve(), dry_run, refresh=resolve)


def clean(ui, source, dry_run):
    host = platform.detect()
    adapter = providers.provider(source or host.native)

    def resolve():
        plan = adapter.clean()
        return [plan if plan.files else replace(plan, argv=())]
    return perform(ui, resolve(), dry_run, refresh=resolve)


def doctor(ui):
    from .system import diagnostics
    report = diagnostics()
    for title, detail in report.items():
        ui.line("warn" if detail.startswith("!") else "text", f"{title} · {detail}")
    return int(any(detail.startswith("!") for detail in report.values()))


def journal(ui, command, path, dry_run):
    if command == "export":
        if not dry_run and Path(path).exists() and not ui.confirm(f"Заменить {path}?"):
            raise EOFError
        ui.line("text", path if dry_run else history.export_history(path))
        return 0
    data = history.history()
    if command == "show":
        for entry in data:
            if entry["id"] == path:
                for line in history.describe(entry).splitlines():
                    ui.line("text", line)
                return 0
        raise Unavailable("Запись не найдена.")
    if not data:
        ui.line("muted", "Журнал пуст.")
    for entry in data:
        ui.line("text", " · ".join(entry[k] for k in ("id", "time", "backend", "action", "status")))
    return 0


def dispatch(ui, action, options):
    if action == "--help":
        return help_text(ui)
    if action in ("install-deb", "refresh", "full-upgrade"):
        adapter = providers.provider("APT")

        def resolve():
            if action == "full-upgrade":
                return [adapter.plan_full_upgrade()]
            return [adapter.plan_refresh() if action == "refresh" else adapter.plan_deb(options.path)]
        return perform(ui, resolve(), options.dry_run, refresh=resolve)
    if action in ("drivers", "backup"):
        from .services import driver_command, backup_command
        return (driver_command if action == "drivers" else backup_command)(ui, **vars(options))
    handlers = {"search": search, "remove": remove, "update": update, "history": journal,
                "list": list_packages, "doctor": doctor, "clean": clean}
    return handlers[action](ui, **vars(options))
