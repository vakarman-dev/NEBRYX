"""Small synchronous facade for Qt workers. UI code never runs native managers directly."""
from . import platform, providers
from .config import save_settings, settings
from .execution import render
from .history import history, export_history
from .providers import search
from .sources import Unavailable


class Cancelled(Exception):
    pass


def sources():
    return list(platform.detect().sources)


def installed(source="", scope=""):
    return providers.installed(source, scope, versions=True)


def info(ref):
    return providers.provider(ref.source, ref.scope).info(ref.id)


def overview():
    from . import system
    return system.overview()


def diagnostics():
    from . import system
    return system.diagnostics()


def devices():
    from . import drivers as service
    return service.devices()


def drivers():
    from .drivers import report
    return report("list")


def snapshots():
    from .backup import snapshots as status
    return status()


def backup(kind, path):
    from .backup import backup as export
    return export(kind, path)


class ReadOnlyPreview(str):
    """Plan text with no executable steps. Show details without asking for consent."""


def update_summary():
    plans = providers.updates()
    size = None if any(p.size is None for p in plans) else sum(p.size for p in plans)
    blocked = "\n".join(p.blocked for p in plans if p.blocked)
    return dict(text="\n\n".join(map(render, plans)), count=sum(len(p.changes) for p in plans),
                size=size, blocked=blocked, actionable=not blocked and any(p.argv for p in plans))


def plan(args):
    from .cli import parse
    action, options = parse(["nebryx", *args])
    if action == "backup" and options.command == "restore":
        from .backup import preview, restore_plans, kind
        text = preview(options.path)
        if kind(options.path) == "config":
            return text
        plans = restore_plans(options.path)
    elif action == "drivers" and options.command == "install":
        from .drivers import plan_install
        plans = plan_install(options.pci)
    elif action == "update":
        plans = providers.updates(options.source, options.scope)
    elif action == "clean":
        plans = [providers.provider(options.source or platform.detect().native).clean()]
    elif action in ("install", "remove") and (options.source or options.scope):
        adapter = providers.provider(options.source or "Flathub", options.scope)
        plans = [adapter.plan_install(options.term) if action == "install" else
                 adapter.plan_remove(options.term)]
    else:
        raise ValueError("Недопустимая операция")
    summary = "\n\n".join(map(render, plans))
    if any(p.blocked for p in plans):
        raise Unavailable(summary)
    if action == "backup":
        summary = text + "\n" + summary
    if not any(p.argv for p in plans):
        return ReadOnlyPreview(summary or "Изменений нет.")
    return summary


def apply(args):
    from .terminal import launch
    code = launch(args)
    if code == 130:
        raise Cancelled()
    if code:
        raise Unavailable(f"NEBRYX · код {code}. Проверь журнал операций.")
    return "NEBRYX · OK"
