"""Scoped Flatpak inventory and Flathub plans. Never configure a remote."""
from __future__ import annotations

from . import sources
from .models import Change, OperationPlan, PackageRef
from .sources import SCOPES, Unavailable


def _app_id(value: str) -> str:
    if not sources.APP_ID.fullmatch(value):
        raise Unavailable("Некорректный ID Flatpak.")
    return value


class Flatpak:
    source = "Flathub"

    def __init__(self, scope: str = ""):
        if scope and scope not in SCOPES:
            raise ValueError("Укажи область Flatpak --user или --system.")
        self.scope = scope

    def _area(self) -> str:
        if not self.scope:
            raise Unavailable("Укажи область Flatpak --user или --system.")
        return self.scope

    def _remote(self) -> str:
        return sources.flathub_scope(self.scope)

    def search(self, term: str, partial: bool = False) -> list[PackageRef]:
        scope = self._remote()
        hits = sources.flathub_matches(scope, term, partial)
        return [PackageRef(app, title, self.source, scope, origin="flathub")
                for app, title in sorted(hits.items())]

    def info(self, name: str) -> PackageRef:
        _app_id(name)
        scope = self._remote()
        rows = sources.read("flatpak", "remote-ls", scope, "--app",
                            "--columns=application,name,version", "flathub", timeout=35)
        for row in rows:
            fields = row.split("\t")
            if len(fields) == 3 and fields[0] == name:
                installed = next((ref.installed for ref in Flatpak(scope).versions()
                                  if ref.id == name and ref.origin == "flathub"), "")
                return PackageRef(name, fields[1], self.source, scope, installed,
                                  fields[2], "flathub")
        raise Unavailable(f"{name} не найден в Flathub {scope}.")

    def list(self) -> list[PackageRef]:
        return [PackageRef(app, title, self.source, area, origin=origin)
                for area in ((self.scope,) if self.scope else SCOPES)
                for app, title, origin in sources.flatpak_apps(area)]

    def versions(self) -> list[PackageRef]:
        result = []
        for area in ((self.scope,) if self.scope else SCOPES):
            rows = sources.read("flatpak", "list", area, "--app",
                                "--columns=application,name,origin,version", timeout=35)
            for row in rows:
                fields = row.split("\t")
                if len(fields) != 4:
                    raise Unavailable("Некорректный ответ Flatpak.")
                app, title, origin, version = fields
                result.append(PackageRef(_app_id(app), title, self.source, area,
                                         installed=version, origin=origin))
        return result

    def plan_install(self, name: str) -> OperationPlan:
        scope = self.scope or self._remote()
        args = sources.Match(self.source, _app_id(name), scope).install()
        return OperationPlan("install", self.source, tuple(args),
                             (Change("install", name, requested=True),))

    def plan_remove(self, name: str) -> OperationPlan:
        args = ("flatpak", "uninstall", self._area(), "--app", _app_id(name))
        return OperationPlan("remove", self.source, args,
                             (Change("remove", name, requested=True),))

    def plan_update(self, preview: bool = True) -> OperationPlan:
        scope = self._area()
        changes = []
        if preview:
            rows = sources.read("flatpak", "remote-ls", scope, "--updates",
                                "--columns=application,version", timeout=35)
            for row in rows:
                fields = row.split("\t")
                if len(fields) != 2:
                    raise Unavailable("Не удалось проверить план обновления Flatpak.")
                changes.append(Change("upgrade", _app_id(fields[0]), new=fields[1]))
        warnings = (f"Flatpak {scope} обновляет приложения и среды из настроенных источников. "
                    "Проверь окончательный список изменений в Flatpak.",)
        return OperationPlan("update", self.source, ("flatpak", "update", scope),
                             tuple(changes), warnings)

    def clean(self) -> OperationPlan:
        return OperationPlan("clean", self.source, (),
                             blocked="Удаление сред Flatpak не входит в очистку кэша.")

    def check(self) -> dict[str, str]:
        scope = self._remote()
        count = len(sources.flatpak_apps(scope, remote=True, cached=True))
        return {"Flathub": f"{scope} · в кэше {count}"}
