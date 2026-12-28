"""Small local inventory for the home page and independent read-only checks."""
from pathlib import Path
import shutil

from . import driver_hardware, history, platform, providers
from .sources import Unavailable, read

_UNKNOWN = "не определено"


def _fields(path):
    try:
        lines = Path(path).read_text(errors="replace").splitlines()
    except OSError:
        return {}
    return {key.strip(): value.strip() for line in lines
            for key, sep, value in (line.partition(":"),) if sep and value.strip()}


def _usage(available, total):
    return f"{(total - available) / 2**30:.1f} / {total / 2**30:.1f} GiB"


def overview():
    """Never contact a repository or require installed desktop packages here."""
    host = platform.detect()
    cpu = _fields("/proc/cpuinfo")
    memory = _fields("/proc/meminfo")
    try:
        ram = _usage(*(int(memory[key].split()[0]) * 1024 for key in ("MemAvailable", "MemTotal")))
    except (ValueError, KeyError, IndexError):
        ram = _UNKNOWN
    try:
        disk = shutil.disk_usage("/")
        storage = _usage(disk.free, disk.total)
    except OSError:
        storage = _UNKNOWN
    try:
        recent = history.history()[:3]
        last = "\n".join(f"{e['time']} · {e['backend']} · {e['action']} · {e['status']}"
                         for e in recent) or "Нет записей"
    except (OSError, ValueError, Unavailable):
        last = _UNKNOWN
    return {
        "os": host.pretty,
        "kernel": f"{host.kernel} · {host.arch}",
        "cpu": cpu.get("model name") or cpu.get("Hardware") or cpu.get("Processor") or _UNKNOWN,
        "gpu": ", ".join(gpu.name for gpu in driver_hardware.scan()) or _UNKNOWN,
        "memory": ram,
        "storage": storage,
        "sources": ", ".join(host.sources) or _UNKNOWN,
        "last": last,
    }


def _network():
    # A local link does not establish DNS/Internet access. Do not send pings or
    # diagnostic traffic to a third party to infer reachability.
    try:
        links = [p.joinpath("operstate").read_text().strip()
                 for p in Path("/sys/class/net").iterdir() if p.name != "lo"]
    except OSError:
        return _UNKNOWN
    if "up" in links:
        return "Есть активный интерфейс. Доступ к репозиториям проверяется отдельно."
    if links and all(state == "down" for state in links):
        return "! Все сетевые интерфейсы выключены."
    return _UNKNOWN


def _arch_audit():
    report = {}
    try:
        read("pacman", "-Dk")
        report["pacman -Dk"] = "OK"
    except Unavailable as exc:
        report["pacman -Dk"] = f"! {exc}"
    try:
        repos = read("pacman-conf", "--repo-list")
        # A repo with no override prints nothing and inherits the global policy.
        default = read("pacman-conf", "SigLevel")
        for repo in repos:
            policy = " ".join(read("pacman-conf", "--repo", repo, "SigLevel") or default)
            unsafe = any(word in {"Never", "Optional", "PackageNever", "PackageOptional",
                                  "PackageTrustAll", "TrustAll"} for word in policy.split())
            report[f"SigLevel · {repo}"] = ("! " if unsafe else "") + (policy or _UNKNOWN)
        if not repos:
            report["SigLevel"] = _UNKNOWN
        paths = read("pacman-conf", "DBPath")
        if len(paths) == 1 and Path(paths[0]).is_absolute():
            lock = Path(paths[0]) / "db.lck"
            try:
                lock.lstat()
            except FileNotFoundError:
                report["Pacman lock"] = "OK"
            else:
                report["Pacman lock"] = f"! Есть {lock}. Проверь процессы Pacman."
        else:
            report["Pacman lock"] = _UNKNOWN
    except (Unavailable, OSError) as exc:
        report["pacman-conf"] = f"{_UNKNOWN} · {exc}"
    return report


def diagnostics():
    host = platform.detect()
    report = {"Сеть": _network()}
    try:
        summary = driver_hardware.host()
        report.update(summary.summary())
        if summary.free < 64 * 2**20:
            report["Свободно /"] = "! Меньше 64 MiB"
        for gpu in driver_hardware.scan():
            report[gpu.pci] = f"{gpu.name} · {gpu.module}"
    except OSError as exc:
        report["Оборудование"] = f"{_UNKNOWN} · {exc}"
    if not host.native:
        report["Системный менеджер"] = "! Не поддерживается или недоступен"
    else:
        report["sudo"] = shutil.which("sudo") or "Нет sudo для системных операций"
    if host.native == "Pacman":
        report["paccache"] = shutil.which("paccache") or "Недоступна очистка кэша Pacman"
        report.update(_arch_audit())
    if host.native == "APT":
        try:
            issues = read("dpkg", "--audit")
            report["dpkg --audit"] = "! " + "\n".join(issues) if issues else "OK"
        except Unavailable as exc:
            report["dpkg --audit"] = f"! {exc}"
    for source in host.sources:
        try:
            results = providers.provider(source).check()
            for title, value in results.items():
                if source == "APT":
                    if not value.startswith(("OK", "unknown")):
                        value = "! " + value
                    title = f"APT · {title}"
                report[title] = value
        except (Unavailable, OSError, ValueError) as exc:
            report["AUR RPC" if source == "AUR" else source] = f"! {history.redact(str(exc))}"
    return report
