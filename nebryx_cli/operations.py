"""Queries and maintenance commands outside the installation path."""
from pathlib import Path
import shlex
import shutil
import subprocess
import sys

from . import sources
from .sources import Match, SCOPES, SOURCES, Unavailable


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
    return 0


def search(ui, term):
    found = failed = exact = False
    ui.line("accent", "   ИСТОЧНИК   ПАКЕТ")
    for src in SOURCES:
        try:
            for hit in sources.matches(src, term, partial=True):
                found = True
                exact |= hit.name.casefold() == term.casefold()
                ui.line("text", f"   {src:<11}{hit.name}")
        except Unavailable as exc:
            failed = True
            ui.line("warn", f"!  {src:<11}{exc}")
    ui.line()
    if exact:
        ui.line("muted", f"   Для установки выполни «установить {shlex.quote(term)}».")
    elif found:
        ui.line("muted", "   Для установки укажи точное имя или ID из списка.")
    if failed:
        ui.line("warn", "!  Поиск неполный.")
    elif not found:
        ui.line("bad", f"×  Пакет {term} не найден.")
    return int(failed or not found)


def inventory(ui, source=None, scope=None):
    """Pacman and yay share exactly one local database."""
    entries, failed = [], False
    if source != "Flathub" and not scope:
        try:
            entries.extend((Match("Pacman", name), name)
                           for name in sorted(sources.pacman_names(installed=True)))
        except Unavailable as exc:
            failed = True
            ui.line("warn", f"!  Pacman/AUR  {exc}")
    if source in (None, "Flathub"):
        for area in ([scope] if scope else SCOPES):
            try:
                for app, title, origin in sources.flatpak_apps(area):
                    if source == "Flathub" and origin != "flathub":
                        continue
                    label = "Flathub" if origin == "flathub" else origin or "Flatpak"
                    entries.append((Match(label, app, area), title))
            except Unavailable as exc:
                failed = True
                ui.line("warn", f"!  Flatpak {area}  {exc}")
    return entries, failed


def display(entry):
    if entry.scope:
        return f"{entry.source} {entry.scope}", entry.name
    return "Pacman/AUR", entry.name


def list_packages(ui):
    entries, failed = inventory(ui)
    ui.line("accent", "   ИСТОЧНИК          ПАКЕТ")
    for item, _ in entries:
        source, name = display(item)
        ui.line("text", f"   {source:<17}  {name}")
    return int(failed)


def remove(ui, term, source, scope, dry_run):
    if source in ("Pacman", "AUR") and scope:
        raise ValueError("Область доступна только для Flatpak.")
    entries, failed = inventory(ui, source, scope)
    key = term.casefold()
    ids = {item for item, _ in entries if item.name.casefold() == key}
    titles = {item for item, title in entries if item.scope and title.casefold() == key}
    if not any(item.scope for item in ids):
        ids.update(titles)
    options = sorted(ids, key=lambda item: (bool(item.scope), item.name, item.scope))
    if not options:
        ui.line("warn" if failed else "bad", "!  Проверка неполная." if failed
                else f"×  Пакет {term} не установлен.")
        return 1
    if len(options) > 1:
        rows = [(label + "  ", name) for label, name in map(display, options)]
        i = ui.choose(f"Откуда удалить {term}?", rows,
                      "   Укажи --pacman или полный ID с --user либо --system.")
        if i is None:
            return 1
        target = options[i]
    else:
        target = options[0]
        if failed and not dry_run:
            if not sys.stdin.isatty():
                ui.line("warn", "   Уточни источник флагом --pacman, --user или --system.")
                return 1
            if not ui.confirm(f"Проверка неполная. Удалить из {display(target)[0]}?"):
                raise EOFError
    args = (["flatpak", "uninstall", target.scope, "--app", target.name] if target.scope
            else ["sudo", "pacman", "-R", target.name])
    if dry_run:
        ui.line("accent", "→  " + shlex.join(args))
        return 0
    if execute(ui, args):
        return 1
    if target.scope:
        present = any(app == target.name for app, _, _ in sources.flatpak_apps(target.scope))
    else:
        present = target.name in sources.pacman_names(installed=True)
    if present:
        ui.line("warn", f"!  Пакет остался установлен · {target.name}")
        return 1
    ui.line("ok", f"✓  Удалено · {target.name}")
    return 0


def execute(ui, args):
    ui.line("accent", "→  " + shlex.join(args))
    code = subprocess.run(args).returncode
    if code in (-2, 130):
        raise KeyboardInterrupt
    if code:
        ui.line("bad", f"×  Ошибка · {args[0]} (код {code})")
    return int(bool(code))


def update(ui):
    if shutil.which("yay"):
        args = ["yay", "-Syu"]
    else:
        ui.line("warn", "!  Нет yay. Обновление AUR пропущено.")
        args = ["sudo", "pacman", "-Syu"]
    if execute(ui, args):
        return 1
    if shutil.which("flatpak"):
        for scope in SCOPES:
            if execute(ui, ["flatpak", "update", scope]):
                return 1
    else:
        ui.line("muted", "–  Нет Flatpak.")
    return 0


def clean(ui):
    rows = sources.read("paccache", "-d", "-k", "3", "-vv", "-z", "--nocolor", timeout=60)
    # -vv -z prints absolute paths separated by NUL, independent of the locale.
    paths = {Path(path) for row in rows if "\0" in row for path in row.split("\0") if path}
    if not paths:
        ui.line("muted", "–  Кэш пакетов · 0 Б")
        return 0
    size = sum(path.lstat().st_size for path in paths)
    ui.line("text", f"   Кэш Pacman · {size:,} Б ({size / 2**20:.2f} МиБ)".replace(",", " "))
    if not ui.confirm("Оставить три последние версии каждого пакета и удалить более старые?"):
        raise EOFError
    return execute(ui, ["sudo", "paccache", "-r", "-k", "3"])


def doctor(ui):
    failed = False
    for cmd in ("bash", "python3", "pacman", "sudo", "yay", "flatpak", "paccache"):
        path = shutil.which(cmd)
        if path:
            ui.line("ok", f"✓  {cmd:<11}{path}")
        else:
            failed = True
            ui.line("warn", f"!  Нет утилиты {cmd}")
    for title, query in [
        ("Базы Pacman", lambda: len(sources.pacman_names())),
        ("Установлено Pacman/AUR", lambda: len(sources.pacman_names(installed=True))),
        ("AUR RPC", check_aur),
        ("Flathub", check_flathub),
    ]:
        try:
            ui.line("ok", f"✓  {title} · {query()}")
        except Unavailable as exc:
            failed = True
            ui.line("warn", f"!  {title} · {exc}")
    return int(failed)


def check_aur():
    sources.aur_names("yay")
    return "доступен"


def check_flathub():
    scope = sources.flathub_scope()
    count = len(sources.flatpak_apps(scope, remote=True, cached=True))
    return f"{scope} · в кэше {count}"


def dispatch(ui, action, options):
    if action == "--help":
        return help_text(ui)
    handlers = {"search": search, "remove": remove, "update": update,
                "list": list_packages, "doctor": doctor, "clean": clean}
    return handlers[action](ui, **vars(options))
