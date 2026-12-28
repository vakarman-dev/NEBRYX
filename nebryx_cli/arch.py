"""Pacman and AUR providers for Arch/CachyOS. Only read operations run here."""
from __future__ import annotations

from pathlib import Path
import shutil
import subprocess

from . import sources
from .models import Change, OperationPlan, PackageRef
from .sources import Unavailable, helper, require_helper


_REVIEW = ("AUR содержит сторонний код. Проверь PKGBUILD, исходники и скрипты "
           "перед сборкой. Отмени операцию, если проверка невозможна.")
_ESTIMATE = ("Оценка по локальным базам. Полное обновление -Syu обновит индексы. "
             "Проверь окончательный список, замены и удаления у менеджера.")


def _name(name: str) -> str:
    if not sources.PACKAGE.fullmatch(name):
        raise Unavailable("Некорректное имя пакета Pacman/AUR.")
    return name


def _local_versions() -> dict[str, str]:
    versions = {}
    for row in sources.read("pacman", "-Q"):
        fields = row.split()
        if len(fields) != 2:
            raise Unavailable("Некорректный ответ pacman -Q")
        versions[_name(fields[0])] = fields[1]
    return versions


def _update_preview() -> tuple[tuple[Change, ...], int, tuple[str, ...]]:
    # -Sup can silently succeed with no results if the sync databases are missing.
    sources.pacman_names()
    # -p uses the native resolver without downloading, refreshing or committing.
    rows = sources.read("pacman", "-Sup", "--print-format", "%n\t%v\t%s", timeout=60)
    old = _local_versions()
    changes = []
    size = 0
    for row in rows:
        fields = row.split("\t")
        if len(fields) != 3 or not fields[1] or not fields[2].isdecimal():
            raise Unavailable("Не удалось проверить план Pacman.")
        name, version, download = fields
        _name(name)
        changes.append(Change("upgrade" if name in old else "install",
                              name, old.get(name, ""), version))
        size += int(download)
    warnings = [_ESTIMATE]
    if shutil.which("pacman-conf"):
        for key in ("IgnorePkg", "IgnoreGroup", "HoldPkg"):
            values = sources.read("pacman-conf", key)
            if values:
                warnings.append(f"{key}: {' '.join(values)}")
    else:
        warnings.append("Нет pacman-conf. Исключения и удержания неизвестны.")
    return tuple(changes), size, tuple(warnings)


def _aur_updates(command: str) -> tuple[Change, ...]:
    # Like pacman -Qu, helpers can exit 1 when there are no updates.
    try:
        proc = subprocess.run((command, "-Qua", "-q"), stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, errors="replace", timeout=35)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise Unavailable(f"Не удалось проверить обновления AUR ({command}): {exc}") from exc
    if proc.returncode == 1 and not (proc.stdout or proc.stderr):
        return ()
    if proc.returncode or proc.stderr.strip():
        raise Unavailable(proc.stderr.strip() or f"Ошибка {command} -Qua ({proc.returncode})")
    return tuple(Change("upgrade", _name(row)) for row in proc.stdout.splitlines())


class Pacman:
    source = "Pacman"

    def search(self, term: str, partial: bool = False) -> list[PackageRef]:
        return [PackageRef(hit.name, hit.name, self.source, origin="pacman -Slq")
                for hit in sources.matches(self.source, term, partial)]

    def info(self, name: str) -> PackageRef:
        _name(name)
        # -Sl lists configured repositories in priority order, including CachyOS.
        # Avoid parsing translated field labels in -Si.
        for row in sources.read("pacman", "-Sl"):
            fields = row.split()
            if len(fields) >= 3 and fields[1] == name:
                return PackageRef(name, name, self.source,
                                  installed=_local_versions().get(name, ""),
                                  candidate=fields[2], origin=fields[0])
        raise Unavailable(f"Нет пакета {name} в локальных базах Pacman.")

    def list(self) -> list[PackageRef]:
        return [PackageRef(name, name, "Pacman", origin="pacman -Qq")
                for name in sorted(sources.pacman_names(installed=True))]

    def versions(self) -> list[PackageRef]:
        # A foreign package is not necessarily from the AUR.
        return [PackageRef(name, name, "Pacman", installed=version, origin="pacman -Q")
                for name, version in sorted(_local_versions().items())]

    def plan_install(self, name: str) -> OperationPlan:
        args = sources.Match(self.source, _name(name)).install()
        return OperationPlan("install", self.source, tuple(args),
                             (Change("install", name, requested=True),), requires_root=True)

    def plan_remove(self, name: str) -> OperationPlan:
        return OperationPlan("remove", "Pacman", ("sudo", "pacman", "-R", _name(name)),
                             (Change("remove", name, requested=True),), requires_root=True)

    def plan_update(self, preview: bool = True) -> OperationPlan:
        changes, size, warnings = _update_preview() if preview else ((), None, (_ESTIMATE,))
        if not helper():
            warnings += ("Нет yay или paru. Обновление AUR пропущено.",)
        return OperationPlan("update", self.source, ("sudo", "pacman", "-Syu"),
                             changes, warnings, requires_root=True, size=size)

    def clean(self) -> OperationPlan:
        rows = sources.read("paccache", "-d", "-k", "3", "-vv", "-z", "--nocolor", timeout=60)
        # -vv -z prints absolute paths separated by NUL, independent of locale.
        paths = sorted({item for row in rows if "\0" in row
                        for item in row.split("\0") if item})
        if any(not Path(path).is_absolute() for path in paths):
            raise Unavailable("Не удалось проверить список файлов paccache.")
        if not paths:
            return OperationPlan("clean", "Pacman", (), size=0)
        size = sum(Path(path).lstat().st_size for path in paths)
        return OperationPlan("clean", "Pacman", ("sudo", "paccache", "-r", "-k", "3"),
                             warnings=("Сохраняются три последние версии каждого пакета.",),
                             requires_root=True, size=size, files=tuple(paths))

    def check(self) -> dict[str, str]:
        return {"Базы Pacman": str(len(sources.pacman_names())),
                "Установлено Pacman/AUR": str(len(sources.pacman_names(installed=True)))}


class Aur(Pacman):
    """The local database, removal and cache belong to pacman, not the helper."""

    source = "AUR"

    def search(self, term: str, partial: bool = False) -> list[PackageRef]:
        key = term.casefold()
        packages = []
        for record in sources.aur_rpc(term, partial):
            name = record["Name"]
            if (key in name.casefold() if partial else key == name.casefold()):
                version = record.get("Version", "")
                if not isinstance(version, str) or (version and not version.isprintable()):
                    raise Unavailable("Некорректная версия в ответе AUR.")
                packages.append(PackageRef(name, name, self.source,
                                           candidate=version, origin="AUR RPC"))
        return sorted(packages, key=lambda ref: ref.id)

    def info(self, name: str) -> PackageRef:
        found = self.search(_name(name))
        if len(found) != 1:
            raise Unavailable(f"Нет однозначного совпадения {name} в AUR.")
        ref = found[0]
        return PackageRef(ref.id, ref.name, ref.source, installed=_local_versions().get(ref.id, ""),
                          candidate=ref.candidate, origin=ref.origin)

    def plan_install(self, name: str) -> OperationPlan:
        args = sources.Match(self.source, _name(name)).install()
        return OperationPlan("install", self.source, tuple(args),
                             (Change("install", name, requested=True),), warnings=(_REVIEW,))

    def plan_update(self, preview: bool = True) -> OperationPlan:
        # Exactly one full upgrade. Never refresh the databases separately (-Sy).
        command = require_helper()
        changes, _, warnings = _update_preview() if preview else ((), None, (_ESTIMATE,))
        if preview:
            changes += _aur_updates(command)
        return OperationPlan("update", self.source, (command, "-Syu"),
                             changes, (*warnings, _REVIEW))

    def check(self) -> dict[str, str]:
        sources.aur_names("yay")
        return {"AUR RPC": "доступен", "AUR helper": helper() or "Нет yay или paru"}
