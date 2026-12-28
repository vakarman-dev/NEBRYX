"""Portable inventory and preferences. Backups never contain executable plans."""
import csv
from dataclasses import replace
import json
from pathlib import Path
import re
import shutil

from . import config, platform, providers
from .models import OperationPlan
from .sources import APP_ID, PACKAGE, SCOPES, Unavailable, read
from .storage import atomic_write, read_json


# The local Pacman DB doesn't establish an AUR origin. Never infer one from a
# package name or accept a foreign URL as a restore source.
_IDS = {
    "APT": re.compile(r"[a-z0-9][a-z0-9+.-]+(?::[a-z0-9][a-z0-9-]*)?"),
    "Pacman": PACKAGE,
    "Flathub": APP_ID,
}
_MAX_BYTES = 8 << 20


def _inventory():
    refs, errors = providers.installed(versions=True, all_sources=True)
    if errors:
        raise Unavailable("Не удалось получить полный список пакетов.\n" + "\n".join(errors))
    return [{"id": ref.id, "source": ref.source, "scope": ref.scope, "version": ref.installed,
             "remote": ref.origin if ref.scope else ""} for ref in refs]


def _key(row):
    return row["source"], row["scope"], row["id"]


def _validate(data):
    if (not isinstance(data, dict) or type(data.get("schema")) is not int or data["schema"] != 1
            or data.get("kind") not in ("config", "packages")):
        raise ValueError("Неизвестный формат резервной копии.")
    if data["kind"] == "config":
        if data.keys() != {"schema", "kind", "settings"}:
            raise ValueError("Лишние или отсутствующие поля в копии настроек.")
        data["settings"] = config.validate(data["settings"])
        return data
    if (data.keys() != {"schema", "kind", "distro", "arch", "packages"}
            or not isinstance(data["packages"], list)
            or any(not isinstance(data[k], str) or not re.fullmatch(r"[a-zA-Z0-9_.-]*", data[k])
                   for k in ("arch", "distro"))):
        raise ValueError("Неверное описание системы или списка пакетов.")
    seen = set()
    for item in data["packages"]:
        if (not isinstance(item, dict)
                or item.keys() != {"id", "source", "scope", "version", "remote"}
                or any(not isinstance(v, str) or not v.isprintable() or len(v) > 512
                       for v in item.values())):
            raise ValueError("Недопустимые поля записи пакета.")
        source, scope, name = key = _key(item)
        if source not in _IDS or not _IDS[source].fullmatch(name) or key in seen:
            raise ValueError("Неизвестный источник, недопустимый ID или дубликат пакета.")
        seen.add(key)
        if source == "Flathub":
            if scope not in SCOPES or not re.fullmatch(r"[A-Za-z0-9_.-]*", item["remote"]):
                raise ValueError("Недопустимая область или источник Flatpak.")
        elif scope or item["remote"] or not item["version"]:
            raise ValueError("Неверная запись системного пакета.")
    return data


def _load(path):
    try:
        return _validate(read_json(path, _MAX_BYTES))
    except RecursionError as exc:
        raise ValueError("Недопустимая вложенность JSON.") from exc


def backup(kind: str, path: str) -> str:
    data = {"schema": 1, "kind": kind}
    if kind == "config":
        data["settings"] = config.settings()
    elif kind == "packages":
        host = platform.detect()
        data.update(distro=host.id, arch=host.arch, packages=_inventory())
    text = json.dumps(_validate(data), ensure_ascii=False, indent=2) + "\n"
    if len(text.encode("utf-8")) > _MAX_BYTES:
        raise ValueError("Слишком большой файл резервной копии.")
    atomic_write(path, text)
    return str(path)


def kind(path: str) -> str:
    return _load(path)["kind"]


def _config_preview(data):
    if data["kind"] != "config":
        raise ValueError("Нужна резервная копия настроек.")
    return "Заменить настройки NEBRYX\n" + json.dumps(
        data["settings"], ensure_ascii=False, indent=2, sort_keys=True)


def restore_config(path: str, expected: str) -> None:
    data = _load(path)
    if _config_preview(data) != expected:
        raise Unavailable("Файл изменился. Повтори проверку настроек.")
    config.save_settings(data["settings"])


def _missing(data):
    current = {_key(row): row for row in _inventory()}
    missing = []
    for row in data["packages"]:
        existing = current.get(_key(row))
        if existing is None:
            missing.append(row)
        elif existing["remote"] != row["remote"]:
            raise Unavailable(f"{row['id']} уже установлен из другого источника Flatpak.")
    return missing


def preview(path: str) -> str:
    data = _load(path)
    if data["kind"] == "config":
        return _config_preview(data)
    missing = _missing(data)
    lines = [f"{data['distro']} · {data['arch']} · пакетов {len(data['packages'])}",
             f"Отсутствуют локально · {len(missing)}",
             "Восстановление добавляет недостающие пакеты из текущих источников. "
             "Версии в списке справочные. Откат системы не выполняется."]
    lines.extend(" ".join(filter(None, (item["remote"] or item["source"], item["scope"],
                                         item["id"], item["version"]))) for item in missing)
    return "\n".join(lines)


def restore_plans(path: str) -> list[OperationPlan]:
    """Resolve missing exact IDs again on the current system, never replay commands."""
    data = _load(path)
    if data["kind"] != "packages":
        raise ValueError("Нужна резервная копия пакетов.")
    host = platform.detect()
    if data["distro"] != host.id or data["arch"] != host.arch:
        raise Unavailable("Копия создана для другой системы или архитектуры.")
    missing = _missing(data)
    for item in missing:
        source, scope, name = _key(item)
        host.require(source)
        if source == "Flathub" and item["remote"] != "flathub":
            raise Unavailable(f"{name} · восстановление из стороннего источника Flatpak недоступно.")
    plans = []
    for item in missing:
        source, scope, name = _key(item)
        adapter = providers.provider(source, scope)
        # APT validates and pins the policy candidate during its simulation.
        # Pacman may silently resolve a group or provider without this check.
        if source != "APT" and adapter.info(name).id != name:
            raise Unavailable(f"Не найден точный пакет {name}.")
        plan = adapter.plan_install(name)
        warning = f"{name} · версия в копии {item['version'] or 'не определено'}. Устанавливается доступная."
        plans.append(replace(plan, action="restore", warnings=(*plan.warnings, warning)))
    return plans


def _btrfs_root():
    mounts = Path("/proc/self/mountinfo").read_text().splitlines()
    return any(len(line.split()) >= 5 and line.split()[4] == "/" and " - btrfs " in line
               for line in mounts)


def snapshots() -> str:
    """Only report positive evidence. Never mount a volume or invoke Timeshift as root."""
    evidence = []
    if shutil.which("snapper"):
        try:
            rows = read("snapper", "--csvout", "--no-headers", "list-configs", timeout=5)
            if any(row[1:2] == ["/"] for row in csv.reader(rows)):
                evidence.append("Snapper · настроен для /")
        except (Unavailable, csv.Error):
            pass
    if shutil.which("timeshift"):
        try:
            data = read_json("/etc/timeshift/timeshift.json", 1 << 20)
            uuid = data.get("backup_device_uuid") if isinstance(data, dict) else None
            if (isinstance(uuid, str) and re.fullmatch("[a-fA-F0-9-]+", uuid)
                    and (Path("/dev/disk/by-uuid") / uuid).is_block_device()):
                evidence.append("Timeshift · найден настроенный диск")
        except (OSError, ValueError, RecursionError):
            pass
    try:
        if shutil.which("btrfs") and _btrfs_root():
            entries = read("btrfs", "subvolume", "list", "-s", "/", timeout=5)
            count = sum(row.startswith("ID ") for row in entries)
            if count:
                evidence.append(f"Btrfs · снимков {count}")
    except (OSError, Unavailable):
        pass
    return "\n".join(evidence) or "Доступность снимков не подтверждена"
