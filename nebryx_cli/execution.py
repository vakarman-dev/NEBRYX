"""Render, confirm, lock, run and verify a sequence of native operations."""
import shlex
import subprocess

from . import history, runner
from .models import OperationResult, Status
from .sources import Unavailable
from .storage import lock


def render(plan):
    lines = [f"{plan.backend} · {plan.action}"]
    for change in plan.changes:
        versions = " → ".join(v for v in (change.old, change.new) if v)
        lines.append(f"{'*' if change.requested else ' '} {change.action} {change.package} {versions}".rstrip())
    lines.extend(plan.files)
    if plan.size is not None:
        lines.append(f"{plan.size:,} Б".replace(",", " "))
    lines.extend(f"! {msg}" for msg in plan.warnings)
    if plan.blocked:
        lines.append(f"× {plan.blocked}")
    elif plan.argv:
        lines.append("→  " + shlex.join(plan.argv))
    else:
        lines.append("Изменений нет.")
    return "\n".join(lines)


def _record(ui, plans, start, code, status, message, preview=False):
    result = OperationResult(code, status, start, history.now(), message)
    try:
        history.record(plans, result, preview=preview)
    except (OSError, ValueError, Unavailable) as exc:
        ui.line("warn", f"! Журнал недоступен · {exc}")
    return result


def _native(args):
    # Inherit terminal prompts and editors. subprocess.run would call kill() on
    # KeyboardInterrupt. Allow the foreground manager to finish its cleanup.
    child = subprocess.Popen(args)
    interrupted = False
    while True:
        try:
            code = child.wait()
            break
        except KeyboardInterrupt:
            interrupted = True
    return 130 if interrupted else code


def perform(ui, plans, dry_run, *, name="", confirm=True, verify=None, refresh=None):
    """Only call with freshly generated, trusted plans. Never replay a log or import."""
    if not plans:
        ui.line("muted", "Изменений нет.")
        return 0
    start = history.now()
    blocked = any(p.blocked for p in plans)
    for plan in plans:
        if dry_run or confirm or blocked:
            for line in render(plan).splitlines():
                ui.line("warn" if line.startswith("!") else "text", line)
        else:
            for warning in plan.warnings:
                ui.line("warn", f"! {warning}")
    if blocked:
        _record(ui, plans, start, 1, Status.UNSUPPORTED, "\n".join(p.blocked for p in plans))
        return 1
    if dry_run:
        _record(ui, plans, start, 0, Status.NEEDS_CONFIRMATION, "dry-run", preview=True)
        return 0
    completed = 0
    log = []
    ui.messages = []
    try:
        if not any(p.argv for p in plans):
            return 0
        if confirm and not ui.confirm("Применить этот план?"):
            raise EOFError
        with lock():
            if refresh and refresh() != plans:
                raise Unavailable("План изменился. Повтори проверку перед применением.")
            for plan in plans:
                if not plan.argv:
                    continue
                args = list(plan.argv)
                try:
                    if name or plan.backend == "APT":
                        code = runner.run(args, ui, name or plan.action)
                    else:
                        code = _native(args)
                except FileNotFoundError as exc:
                    raise Unavailable(f"Нет утилиты {args[0]}. Проверь зависимости.") from exc
                log.append(f"{plan.backend} · {plan.action} · exit {code}")
                if code in (-2, 130):
                    raise KeyboardInterrupt
                if code:
                    ui.line("bad", f"×  Ошибка · {name or plan.backend} (код {code})")
                    _record(ui, plans, start, code, Status.PARTIAL if completed else Status.FAILED,
                            "\n".join(log + ui.messages))
                    return 1
                completed += 1
            if verify:
                verify()
    except (EOFError, KeyboardInterrupt):
        _record(ui, plans, start, 130, Status.PARTIAL if completed else Status.CANCELLED,
                "\n".join(log + ui.messages + ["Операция отменена."]))
        raise
    except (Unavailable, OSError, ValueError) as exc:
        _record(ui, plans, start, 1, Status.PARTIAL if completed else Status.FAILED,
                "\n".join(log + ui.messages + [str(exc)]))
        raise
    _record(ui, plans, start, 0, Status.SUCCESS, "\n".join(log + ui.messages))
    if not name:
        ui.line("ok", f"✓ Завершено операций · {completed}")
    return 0
