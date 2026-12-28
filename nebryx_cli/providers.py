"""One platform-aware source policy for CLI, desktop and inventory exports."""
from . import arch, platform
from .apt import Apt
from .config import settings
from .flatpak import Flatpak
from .models import OperationPlan, Provider
from .sources import SCOPES, Unavailable


def provider(source, scope="") -> Provider:
    if scope and source != "Flathub":
        raise ValueError("Область доступна только для Flatpak.")
    platform.detect().require(source)
    if source == "Flathub":
        return Flatpak(scope or "")
    return {"Pacman": arch.Pacman, "AUR": arch.Aur, "APT": Apt}[source]()


def selected(source="", scope="", *, local=False, all_sources=False):
    host = platform.detect()
    if scope and source and source != "Flathub":
        raise ValueError("Область доступна только для Flatpak.")
    if source or scope:
        host.require(source or "Flathub")
        return [source or "Flathub"]
    enabled = host.sources if all_sources else settings()["sources"]
    sources = [s for s in host.sources if s in enabled]
    if local and "AUR" in sources and "Pacman" in sources:
        sources.remove("AUR")
    if not sources:
        if not host.native:
            raise Unavailable("Системный менеджер не поддерживается или недоступен. Проверь Flatpak.")
        raise Unavailable("Нет выбранных источников. Укажи источник или измени настройки.")
    return sources


def search(term, source="", scope=""):
    found, errors = [], []
    for src in selected(source, scope):
        try:
            area = scope or settings()["scope"] if src == "Flathub" else ""
            found.extend(provider(src, area).search(term, partial=True))
        except Unavailable as exc:
            errors.append(f"{src} · {exc}")
    return found, errors


def installed(source="", scope="", *, versions=False, all_sources=False):
    found, errors = [], []
    for src in selected(source, scope, local=True, all_sources=all_sources):
        areas = ("",)
        if src == "Flathub":
            area = scope or ("" if all_sources else settings()["scope"])
            areas = (area,) if area else SCOPES
        for area in areas:
            try:
                adapter = provider(src, area)
                refs = (adapter.versions() if versions and src != "APT" else adapter.list())
                found.extend(ref for ref in refs if source != "Flathub" or ref.origin == "flathub")
            except Unavailable as exc:
                errors.append(f"{src} {area} · {exc}")
    return found, errors


def updates(source="", scope=""):
    plans = []
    enabled = selected(source, scope)

    def preview(adapter, area=""):
        # Keep each successful preview visible. A failed source blocks the
        # whole operation in execution.perform, including earlier steps.
        try:
            plans.append(adapter.plan_update())
        except (Unavailable, OSError) as exc:
            label = f"{adapter.source} {area}".rstrip()
            plans.append(OperationPlan("update", adapter.source, (), blocked=f"{label} · {exc}"))

    if "APT" in enabled:
        preview(Apt())
    if "AUR" in enabled and ("Pacman" not in enabled or arch.helper()):
        preview(arch.Aur())
    elif "Pacman" in enabled:
        preview(arch.Pacman())
    if "Flathub" in enabled:
        area = scope or settings()["scope"]
        for target in ((area,) if area else SCOPES):
            preview(Flatpak(target), target)
    return plans
