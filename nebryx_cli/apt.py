"""Debian 13 adapter. Resolve with the host's APT policy and native simulator.

Only the preview commands run here, always without sudo. Execution belongs to
the common transaction layer and retains native prompts and the user's locale.
"""
import hashlib
import os
import platform
from pathlib import Path
import re
import shutil
import subprocess

from .models import Change, OperationPlan, PackageRef
from .sources import Unavailable


_NAME = r"[a-z0-9][a-z0-9+.-]+(?::[a-z0-9][a-z0-9-]*)?"
_VERSION = r"[0-9][A-Za-z0-9+.:~\-]*"
_DPKG = (r"${binary:Package}\t${Architecture}\t${Version}\t${db:Status-Abbrev}"
         r"\t${Essential}\t${Protected}\t${Priority}\n")
_LOCKS = ("/var/lib/dpkg/lock", "/var/lib/dpkg/lock-frontend",
          "/var/lib/apt/lists/lock", "/var/cache/apt/archives/lock")


def _read(*argv, warnings=None):
    """Use machine formats or LC_ALL=C only on bounded, noninteractive reads."""
    try:
        proc = subprocess.run(argv, capture_output=True, stdin=subprocess.DEVNULL,
                              env={**os.environ, "LC_ALL": "C"}, text=True,
                              errors="replace", timeout=45)
    except subprocess.TimeoutExpired as exc:
        raise Unavailable(f"{argv[0]} не отвечает (45 с)") from exc
    except OSError as exc:
        raise Unavailable(str(exc)) from exc
    if proc.returncode in (-2, 130):
        raise KeyboardInterrupt
    if proc.returncode:
        reason = proc.stderr.strip() or proc.stdout.strip() or f"exit {proc.returncode}"
        raise Unavailable(f"{argv[0]}: {reason}")
    if warnings is not None:
        warnings.extend(proc.stderr.strip().splitlines())
    return proc.stdout


def _name(value):
    if not re.fullmatch(_NAME, value) or value.endswith((":any", ":native", ":all")):
        raise Unavailable("Нужно точное имя пакета APT, при необходимости имя:архитектура.")
    return value


def _inventory():
    """Keep hold and protection data from the same dpkg snapshot as versions."""
    for line in _read("dpkg-query", "-W", "-f=" + _DPKG).splitlines():
        fields = line.split("\t")
        if len(fields) != 7:
            raise Unavailable("Не удалось прочитать состояние dpkg.")
        name, arch, version, status, essential, protected, priority = fields
        if status[1:] != "i ":
            continue
        ref = PackageRef(_name(name), name, "APT", installed=version, origin="dpkg")
        critical = essential == "yes" or protected == "yes" or priority == "required"
        yield ref, arch, status.startswith("h"), critical


def _locks():
    """Match active kernel locks by device and inode. Lock files persist when idle."""
    try:
        active = {line.split()[5] for line in Path("/proc/locks").read_text().splitlines()
                  if len(line.split()) >= 6}
        busy = []
        for filename in _LOCKS:
            try:
                entry = Path(filename).stat()
            except FileNotFoundError:
                continue
            if f"{os.major(entry.st_dev):02x}:{os.minor(entry.st_dev):02x}:{entry.st_ino}" in active:
                busy.append(filename)
        return busy
    except OSError:
        return None


def _indexes():
    return [line.strip() for line in _read("apt-cache", "policy").splitlines()
            if line.endswith(" Packages")]


def _release_risks(policy):
    """Match signed Release metadata, even if a sources file uses a moving alias."""
    release = platform.freedesktop_os_release()
    if release.get("ID") == "debian":
        expected = release.get("VERSION_CODENAME")
    else:
        expected = "trixie"  # Velune targets Debian 13.
    if not expected:
        return ["Не удалось определить кодовое имя выпуска Debian."]
    conflicts = set()
    for row in policy.splitlines():
        if not row.strip().startswith("release "):
            continue
        fields = dict(pair.split("=", 1) for pair in row.strip()[8:].split(",") if "=" in pair)
        origin, name = fields.get("o", ""), fields.get("n", "")
        if origin == "Ubuntu" or (origin == "Debian" and name.partition("-")[0] != expected):
            conflicts.add(f"{origin} {name}")
    return [f"Проверь выпуск репозитория · {item} (ожидается {expected})"
            for item in sorted(conflicts)]


def _signature_risks():
    directory = Path("/etc/apt/sources.list.d")
    paths = [Path("/etc/apt/sources.list"), *directory.glob("*.list"), *directory.glob("*.sources")]
    risks = []
    for path in paths:
        if path.is_file():
            for line in path.read_text(errors="replace").splitlines():
                if re.search(r"\b(?:trusted|allow-insecure|allow-weak)\s*[:=]\s*(?:yes|true|1)\b",
                             line.partition("#")[0], re.I):
                    risks.append(f"{path.name}: разрешён непроверенный источник")
    return risks


def _origin(policy, version):
    """Report only sources listed under the selected version, never credentials."""
    selected = False
    result = []
    for line in policy.splitlines():
        row = re.fullmatch(r"\s*(?:\*\*\* )?(\S+)\s+-?\d+(?: \(phased .*\))?\s*", line)
        if row:
            selected = row[1] == version
        elif selected and line.rstrip().endswith(" Packages"):
            result.append(re.sub(r"(?<=://)[^/\s]*@", "", line.strip()))
    return " | ".join(result) or "dpkg"


def _changes(output, requested, native):
    """Fail closed if APT's simulator returns an unrecognised transaction."""
    def normalized(name):
        return name.removesuffix(f":{native}").removesuffix(":all")

    result = []
    for line in output.splitlines():
        if line.startswith("Inst "):
            match = re.match(rf"Inst ({_NAME})(?: \[([^\]]+)\])? \(({_VERSION})(?: |\))", line)
            if not match:
                raise Unavailable(f"Неизвестный формат APT: {line}")
            name, old, new = match.groups()
            action = "upgrade" if old else "install"
        elif line.startswith("Remv "):
            match = re.match(rf"Remv ({_NAME}) \[([^\]]+)\]", line)
            if not match:
                raise Unavailable(f"Неизвестный формат APT: {line}")
            name, old = match.groups()
            new, action = "", "remove"
        else:
            continue
        result.append(Change(action, name, old or "", new, normalized(name) == normalized(requested)))
    totals = re.search(r"(\d+) upgraded, (\d+) newly installed, (\d+) to remove", output)
    if not totals or tuple(map(int, totals.groups())) != tuple(
            sum(c.action == action for c in result) for action in ("upgrade", "install", "remove")):
        raise Unavailable("Итоги симуляции APT не совпали с планом. Проверьте Downgrade и dpkg --audit.")
    return tuple(result)


def _space(changes, local):
    """Upper bound for new data, not counting space freed during the operation."""
    downloads = unpacked = 0
    wanted = [f"{c.package}={c.new}" for c in changes if c.new and not (local and c.requested)]
    for start in range(0, len(wanted), 100):
        batch = wanted[start:start + 100]
        records = _read("apt-cache", "show", "--", *batch)
        sizes = re.findall(r"^Size: (\d+)$", records, re.M)
        installed = re.findall(r"^Installed-Size: (\d+)$", records, re.M)
        if min(len(sizes), len(installed)) < len(batch):
            return None, None
        downloads += sum(map(int, sizes))
        unpacked += 1024 * sum(map(int, installed))
    if local:
        unpacked += local
    return downloads, unpacked


class Apt:
    source = "APT"

    def list(self):
        return [ref for ref, *_ in _inventory()]

    def search(self, term, partial=False):
        key = term.casefold()
        if partial:
            if not key or not re.fullmatch(r"[a-z0-9+.:\-]+", key):
                return []
            rows = _read("apt-cache", "--names-only", "search", "--", re.escape(key))
            names = [row.split(" - ", 1)[0] for row in rows.splitlines()]
            hits = [PackageRef(_name(name), name, "APT", origin="apt-cache")
                    for name in names if key in name]
            if not hits and not _indexes():
                raise Unavailable("Индексы APT отсутствуют. Обновите их явно (sudo apt-get update).")
            return hits
        if not re.fullmatch(_NAME, key):
            return []
        policy = _read("apt-cache", "policy", "--", _name(key))
        # apt-cache falls back to POSIX regex for some unmatched names (e.g.
        # p.thon3). Never turn such a result into an exact installation.
        headers = re.findall(rf"^({_NAME}):$", policy, re.M)
        if headers == [key.partition(":")[0]] and ":" in key:
            if key.rpartition(":")[2] != _read("dpkg", "--print-architecture").strip():
                return []
        elif headers != [key]:
            if not _indexes():
                raise Unavailable("Индексы APT отсутствуют. Обновите их явно (sudo apt-get update).")
            return []
        candidate = re.search(r"^  Candidate: (.+)$", policy, re.M)
        installed = re.search(r"^  Installed: (.+)$", policy, re.M)
        if not candidate or not installed:
            raise Unavailable("Не удалось прочитать apt-cache policy.")
        if candidate[1] == "(none)":
            providers = _read("apt-cache", "showpkg", "--", key).partition("Reverse Provides:")[2]
            names = [row.split()[0] for row in providers.splitlines() if row.strip()]
            if names:
                raise Unavailable(f"{key} — виртуальный пакет. Выберите точное имя: {', '.join(names)}")
            raise Unavailable(f"{key}: нет кандидата. Проверьте индексы, архитектуру и pinning.")
        if not re.fullmatch(_VERSION, candidate[1]):
            raise Unavailable("Некорректная версия кандидата APT.")
        version = "" if installed[1] == "(none)" else installed[1]
        return [PackageRef(key, key, "APT", installed=version, candidate=candidate[1],
                           origin=_origin(policy, candidate[1]))]

    def info(self, name):
        hits = self.search(_name(name.casefold()))
        if not hits:
            raise Unavailable(f"Пакет APT не найден: {name}")
        return hits[0]

    def plan_install(self, name):
        item = self.info(name)
        return self._plan("install", ("install", "--", f"{item.id}={item.candidate}"),
                          item.id, item.candidate)

    def plan_remove(self, name):
        key = _name(name.casefold())
        return self._plan("remove", ("remove", "--", key), key)

    def plan_update(self):
        return self._plan("update", ("upgrade",))

    def plan_full_upgrade(self):
        return self._plan("full-upgrade", ("dist-upgrade",))

    def plan_deb(self, path):
        file = Path(path).resolve()
        if not file.is_file() or file.suffix != ".deb" or not str(file).isprintable():
            raise Unavailable("Укажите путь к существующему файлу .deb.")
        metadata = _read("dpkg-deb", "--field", str(file), "Package", "Architecture",
                         "Version", "Installed-Size")
        fields = dict(line.split(": ", 1) for line in metadata.splitlines() if ": " in line)
        arch = fields.get("Architecture")
        if arch not in {"all", _read("dpkg", "--print-architecture").strip(),
                         *_read("dpkg", "--print-foreign-architectures").split()}:
            raise Unavailable("Несовместимая архитектура DEB.")
        name = _name(fields.get("Package", ""))
        version = fields.get("Version", "")
        if not re.fullmatch(_VERSION, version) or ":" in name:
            raise Unavailable("Некорректные поля DEB.")
        size = fields.get("Installed-Size", "")
        estimate = max(file.stat().st_size, int(size) * 1024 if size.isdigit() else 0)
        # Recomputed under the operation lock before handing the explicit path to APT.
        with file.open("rb") as stream:
            checksum = hashlib.file_digest(stream, "sha256").hexdigest()
        return self._plan("install-deb", ("install", "--", str(file)), f"{name}:{arch}",
                          version, estimate, checksum)

    def _plan(self, action, args, requested="", version="", local=0, checksum=""):
        native = _read("dpkg", "--print-architecture").strip()
        warnings, blocked = [], list(_signature_risks())
        if action in ("update", "full-upgrade"):
            policy = _read("apt-cache", "policy")
            if not any(row.endswith(" Packages") for row in policy.splitlines()):
                blocked.append("Нет индексов APT. Сначала выполните nebryx refresh.")
            blocked.extend(_release_risks(policy))
        if action == "full-upgrade":
            warnings.append("Расширенное обновление может заменить зависимости. "
                            "При запланированном удалении выполнение блокируется.")
        if local:
            warnings.append("Локальный DEB не удостоверен APT. Проверьте происхождение файла. "
                            "При установке dpkg может запустить сценарии пакета от root.")
            warnings.append(f"SHA-256 · {checksum}")
        locks = _locks()
        if locks is None:
            warnings.append("Не удалось проверить блокировки. Их проверит APT.")
        elif locks:
            blocked.append(f"APT/dpkg занят: {', '.join(locks)}")
        output = _read("apt-get", "-s", *args, warnings=warnings)
        changes = _changes(output, requested, native)
        if "DOWNGRADED" in output or "essential packages will be removed" in output:
            blocked.append("APT предупреждает о понижении версии или удалении Essential.")
        if re.search(r"^[1-9]\d* not fully installed or removed", output, re.M):
            blocked.append("Есть незавершённые операции dpkg. Проверьте dpkg --audit.")
        for match in re.finditer(r"^The following packages have been kept back:\n((?: +.+\n)+)", output, re.M):
            warnings.append("Пропущены APT: " + " ".join(match[1].split()))
        held, protected = set(), set()
        for ref, arch, hold, critical in _inventory():
            name = ref.id.split(":")[0]
            key = name if arch in ("all", native) else f"{name}:{arch}"
            if hold:
                held.add(key)
            if critical:
                protected.add(key)
        if held:
            warnings.append("hold: " + ", ".join(sorted(held)))
        for change in changes:
            name = change.package.removesuffix(f":{native}")
            if name in held:
                blocked.append(f"Пакет удержан (hold): {name}")
            if change.action == "remove":
                if name in protected:
                    blocked.append(f"Защищённый системный пакет: {name}")
                elif action != "remove" or not change.requested:
                    blocked.append(f"Незапрошенное удаление: {name}")
            elif action == "remove":
                blocked.append(f"Незапрошенная установка: {name}")
            elif change.requested and change.new != version:
                blocked.append(f"Изменилась версия кандидата: {name}")
        if requested and changes and not any(c.requested for c in changes):
            blocked.append("Симуляция не содержит запрошенного пакета.")
        downloads, unpacked = (None, None) if blocked else _space(changes, local)
        if unpacked is None and not blocked:
            warnings.append("Размер неизвестен. Проверьте свободное место перед установкой.")
        if not blocked and any(c.new for c in changes):
            if (shutil.disk_usage("/").free < max((unpacked or 0) + (downloads or 0), 64 * 2**20)
                    or shutil.disk_usage("/var/cache/apt").free < (downloads or 0)):
                blocked.append("Недостаточно свободного места для установки.")
        guard = () if action == "remove" else ("--no-remove",)
        argv = ("sudo", "apt-get", *guard, *args) if changes else ()
        return OperationPlan(action, "APT", argv, changes, tuple(warnings), True,
                             downloads, blocked="\n".join(blocked))

    def plan_refresh(self):
        risks = list(_signature_risks())
        if _locks():
            risks.append("APT/dpkg занят")
        return OperationPlan("refresh", "APT", ("sudo", "apt-get", "--error-on=any", "update"),
                             warnings=("Обновить подписанные индексы настроенных источников.",),
                             requires_root=True, blocked="\n".join(risks))

    def clean(self):
        # Do not advertise one directory while cleaning a different one.
        cache = _read("apt-config", "shell", "ARCHIVES", "Dir::Cache::archives/d").strip()
        if cache != "ARCHIVES='/var/cache/apt/archives/'":
            raise Unavailable("Неизвестный каталог кэша APT. Очистка отключена.")
        directory = Path("/var/cache/apt/archives")
        files = sorted(path for path in directory.glob("*.deb") if not path.is_symlink() and path.is_file())
        size = sum(path.stat().st_size for path in files)
        warnings = ("apt-get clean очищает также незавершённые загрузки (объём неизвестен).",)
        argv = ("sudo", "apt-get", "clean") if files else ()
        return OperationPlan("clean", "APT", argv, warnings=warnings, requires_root=True,
                             size=size, files=tuple(map(str, files)),
                             blocked="APT/dpkg занят" if _locks() else "")

    def check(self):
        locks = _locks()
        risks = list(_signature_risks())
        report = {"locks": "unknown" if locks is None else ", ".join(locks) or "OK",
                  "signatures": ", ".join(risks) or "unknown (проверяет apt-get update)"}
        try:
            policy = _read("apt-cache", "policy")
            rows = [line for line in policy.splitlines() if line.endswith(" Packages")]
            report["release"] = ", ".join(_release_risks(policy)) or "OK"
            report["indexes"] = f"OK ({len(rows)})" if rows else "Нет индексов APT"
            warnings = []
            _read("apt-get", "-s", "check", warnings=warnings)
            report["dependencies"] = "OK"
            if warnings:
                report["warnings"] = "\n".join(warnings)
        except Unavailable as exc:
            report["dependencies"] = str(exc)
        return report
