"""Presentation of driver and validated restore plans."""
from pathlib import Path

from .execution import perform
from .storage import lock


def driver_command(ui, command, dry_run, pci, **checks):
    from . import drivers
    if command != "install":
        if pci:
            raise ValueError("--pci применяется к drivers install.")
        for line in drivers.report(command, **checks).splitlines():
            ui.line("text", line)
        return 0

    def resolve():
        return drivers.plan_install(pci)
    plans = resolve()
    code = perform(ui, plans, dry_run, refresh=resolve, verify=lambda: drivers.verify(plans))
    if not code and not dry_run:
        ui.line("warn", "После ручной перезагрузки проверь модуль через nebryx drivers status.")
    return code


def backup_command(ui, command, path, dry_run):
    from . import backup
    if command == "snapshots":
        text = backup.snapshots()
    elif command.startswith("export-"):
        kind = command.removeprefix("export-")
        path = path or str(Path.cwd() / f"nebryx-{kind}.json")
        if not dry_run and Path(path).exists() and not ui.confirm(f"Заменить {path}?"):
            raise EOFError
        text = path if dry_run else backup.backup(kind, path)
    else:
        text = backup.preview(path)
    for line in text.splitlines():
        ui.line("text", line)
    if command == "restore":
        if backup.kind(path) == "config":
            if not dry_run:
                if not ui.confirm("Восстановить эти настройки NEBRYX?"):
                    raise EOFError
                with lock():
                    backup.restore_config(path, expected=text)
                ui.line("ok", "Настройки восстановлены.")
        else:
            def resolve():
                return backup.restore_plans(path)
            return perform(ui, resolve(), dry_run, refresh=resolve)
    return 0
