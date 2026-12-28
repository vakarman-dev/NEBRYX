"""Conservative GPU planning. No module loading, firmware writes or reboot."""
from dataclasses import replace
import re

from . import driver_hardware as hw
from .models import Change, OperationPlan
from .providers import provider
from .sources import Unavailable


_NO_PACKAGE = "нет проверенного совместимого пакета"
_RECOVERY = (
    "Есть риск чёрного экрана. Сохрани список пакетов и рабочие версии до установки.",
    "Для восстановления открой TTY (Ctrl+Alt+F3), сверь журнал и верни прежние "
    "совместимые пакеты из проверенного кэша или снимка по инструкции дистрибутива.",
    "Проверь initramfs и DKMS перед ручной перезагрузкой. Затем выполни nebryx drivers status.",
)
_MANUAL = ("Сверь PCI ID со списком NVIDIA Supported Products, ветку с бюллетенями "
           "безопасности и поддержку ядра в документации дистрибутива. "
           "Не смешивай выпуски репозиториев и не отключай Secure Boot.")
_MODULES = {"1002": {"amdgpu", "radeon"}, "8086": {"i915", "xe"}}
_MESA = {"APT": "libgl1-mesa-dri", "Pacman": "mesa"}


def _installed(host):
    src = host.system.native
    if not src:
        raise Unavailable("Системный менеджер не поддерживается.")
    manager = provider(src)
    packages = manager.versions() if src == "Pacman" else manager.list()
    suffix = {"x86_64": ":amd64", "aarch64": ":arm64"}.get(host.system.arch, "")
    return {p.id.removesuffix(suffix): p.installed for p in packages}


def _candidate(host, gpu):
    native = host.system.native
    if gpu.vendor in _MODULES:
        return provider(native).info(_MESA[native])
    if gpu.generation not in ("Pascal", "Ampere"):
        raise Unavailable("Неизвестный PCI ID или виртуальный адаптер.")
    if native == "APT":
        return provider(native).info("nvidia-driver")
    if gpu.generation == "Ampere":
        return provider(native).info("nvidia-open-dkms")
    try:
        return provider(native).info("nvidia-580xx-dkms")
    except Unavailable:
        # Metadata only. AUR code and dependencies require separate manual review.
        return provider("AUR").info("nvidia-580xx-dkms")


def _trusted(ref, host):
    """Match the origin of the selected version, not the distribution label."""
    if not ref.candidate or ref.source != host.system.native:
        return False
    if ref.source == "APT":
        return all(re.fullmatch(
            r"\d+ https?://(?:deb|security|ftp)\.debian\.org/debian(?:-security)?/? "
            r"trixie(?:-security|-updates)?/(?:main|non-free|non-free-firmware|contrib) "
            r"(?:amd64|arm64|all) Packages", line)
            for line in ref.origin.split(" | "))
    return ref.origin in {"core", "extra"} or (
        host.system.id == "cachyos" and bool(re.fullmatch(r"cachyos(?:-v[34]|-znver4)?", ref.origin)))


def _version(version):
    return version.split(":")[-1].split("-", 1)[0]


def _built(host, version):
    """Never claim an untested DKMS source will build on a particular ABI."""
    for kernel in host.headers:
        row = (rf"^nvidia(?:-current)?/{re.escape(version)},\s*{re.escape(kernel)},\s*"
               rf"{re.escape(host.system.arch)}:\s*installed\s*$")
        if not re.search(row, host.dkms, re.M):
            return False
    return True


def _nvidia_conflict(gpu, version, package, component_version):
    """Check the same NVIDIA ABI rules before and after dependency resolution."""
    name = package.partition(":")[0].removeprefix("lib32-")
    if "nvidia" not in name and name != "libcuda1":
        return ""
    if gpu.generation == "Pascal" and "open" in name.split("-"):
        return f"Конфликт с открытым модулем NVIDIA · {package}"
    # Helpers such as nvidia-support and nvidia-kernel-common have independent versions.
    if re.fullmatch(r"(?:nvidia(?:-\d+xx)?(?:-open)?"
                    r"(?:-(?:driver|dkms|kernel-dkms|utils|smi|lts|driver-libs))?"
                    r"|libnvidia-(?:glcore|ml1|eglcore)|libcuda1)", name):
        if _version(component_version) != version:
            return f"Конфликт версий с {package} {component_version}"
    return ""


def _nvidia_checks(gpu, host, ref, packages):
    version = _version(ref.candidate)
    if gpu.generation == "Pascal" and not version.startswith("580."):
        yield "Для Pascal проверяется проприетарная ветка 580. Указанная версия не подходит."
    if gpu.generation == "Ampere" and not re.fullmatch(r"(?:5[3-9]\d|6\d\d)\.[\d.]+", version):
        yield "Поддержка Ampere для этой версии не подтверждена."
    if gpu.module not in ("nvidia", "nvidia-current"):
        yield f"Активный модуль {gpu.module}. Смена модуля требует ручной проверки."
    if host.boot != "disabled":
        yield f"Secure Boot {host.boot}. Проверь подпись и регистрацию ключа модуля."
    if host.initramfs == hw.UNKNOWN:
        yield "Способ сборки initramfs неизвестен."
    for kernel, state in host.headers.items():
        if host.images.get(kernel, hw.UNKNOWN) == hw.UNKNOWN:
            yield f"Не удалось подтвердить наличие initramfs для {kernel}."
        if state != "OK":
            yield f"Нет подтверждённых заголовков для {kernel} · {state}"
    if not _built(host, version):
        yield f"DKMS {version} не подтверждён для всех ядер. Совместимость ABI неизвестна."
    if "wayland" in host.session.lower() or "niri" in host.session.lower():
        if host.modeset != "Y" or host.fbdev != "Y":
            yield "Для Wayland/Niri проверь nvidia_drm modeset и fbdev."
    elif not host.session.startswith("x11"):
        yield "Совместимость графической сессии неизвестна."
    if gpu.generation == "Pascal" and hw.probe("modinfo", "-F", "license", gpu.module) != "NVIDIA":
        yield "Проприетарный модуль NVIDIA не подтверждён."
    for name, installed in packages.items():
        if conflict := _nvidia_conflict(gpu, version, name, installed):
            yield conflict


def _checks(host, gpu, ref, packages):
    if not _trusted(ref, host):
        yield "Происхождение кандидата не подтверждено."
    if ref.source == "AUR":
        yield "AUR · сторонний код. Проверь PKGBUILD, исходники и зависимости вручную."
    if host.virt != "none" or gpu.generation == "VM":
        yield f"Виртуализация · {host.virt}. Проверь passthrough вручную."
    if host.system.arch != "x86_64":
        yield f"Архитектура {host.system.arch} требует ручной проверки."
    if host.free < 2 * 2**30:
        yield "Для плана драйвера требуется запас 2 GiB на /."
    if gpu.vendor in _MODULES:
        if any(other in packages for other in ("mesa-git", "mesa-tkg-git", "mesa-amber")):
            yield "Проверь конфликт с альтернативной сборкой Mesa."
        if gpu.module not in _MODULES[gpu.vendor]:
            yield "Сначала проверь модуль ядра и firmware."
    else:
        yield from _nvidia_checks(gpu, host, ref, packages)


def _review(host, gpu, packages):
    row = dict(name=gpu.name, pci=gpu.pci, module=gpu.module, candidate=hw.UNKNOWN,
               origin=hw.UNKNOWN, status=hw.UNKNOWN)
    try:
        ref = _candidate(host, gpu)
    except Unavailable as exc:
        row["status"] = f"{_NO_PACKAGE} · {exc}"
        return row, None, [str(exc)]
    row["candidate"] = f"{ref.id} {ref.candidate}"
    row["origin"] = f"{ref.source} · {ref.origin}"
    reasons = list(_checks(host, gpu, ref, packages))
    if reasons:
        row["status"] = f"{_NO_PACKAGE} · " + " ".join(reasons)
    elif ref.id in packages:
        row["status"] = f"Установлен {packages[ref.id]}. Переустановка не нужна."
    else:
        row["status"] = "Проверь план установки и зависимости."
    return row, ref, reasons


def devices() -> list[dict[str, str]]:
    gpus = hw.scan()
    if not gpus:
        return []
    host = hw.host()
    try:
        packages = _installed(host)
    except Unavailable as exc:
        return [dict(name=g.name, pci=g.pci, module=g.module, candidate=hw.UNKNOWN,
                     origin=hw.UNKNOWN, status=str(exc)) for g in gpus]
    return [_review(host, gpu, packages)[0] for gpu in gpus]


def _extras(native, vendor, firmware, vulkan, multilib):
    if vendor not in _MODULES:
        return
    amd = vendor == "1002"
    if native == "APT":
        if firmware:
            yield "firmware-amd-graphics" if amd else "firmware-intel-graphics"
        if vulkan:
            yield "mesa-vulkan-drivers"
        if multilib:
            yield "libgl1-mesa-dri:i386"
            if vulkan:
                yield "mesa-vulkan-drivers:i386"
    else:
        if firmware:
            yield "linux-firmware-amdgpu" if amd else "linux-firmware-intel"
        if vulkan:
            yield "vulkan-radeon" if amd else "vulkan-intel"
        if multilib:
            yield "lib32-mesa"
            if vulkan:
                yield "lib32-vulkan-radeon" if amd else "lib32-vulkan-intel"


def report(action="status", *, firmware=False, vulkan=False, multilib=False):
    host, gpus = hw.host(), hw.scan()
    lines = [f"{k} · {v}" for k, v in host.summary().items()]
    if not gpus:
        return "\n".join([*lines, "GPU · не определено"])
    lines += [f"{gpu.pci} · {gpu.name} · {gpu.module}" for gpu in gpus]
    if action == "detect":
        return "\n".join(lines)
    try:
        packages = _installed(host)
    except Unavailable as exc:
        return "\n".join([*lines, str(exc)])
    native = host.system.native
    for gpu in gpus:
        if action == "list":
            row, _, reasons = _review(host, gpu, packages)
            lines.append(f"{gpu.slot} · {row['candidate']} · {row['origin']} · {row['status']}")
            if reasons and gpu.vendor == "10de":
                lines.append(_MANUAL)
        for key in _extras(native, gpu.vendor, firmware, vulkan, multilib):
            lines.append(f"{key} · {packages.get(key, 'не установлен')}")
    if any(g.vendor in _MODULES for g in gpus):
        lines.append(f"{_MESA[native]} · {packages.get(_MESA[native], 'не установлен')}")
    if any(g.vendor == "10de" for g in gpus):
        lines.extend(f"{k} · {v}" for k, v in sorted(packages.items()) if k.startswith("nvidia"))
        if action == "status":
            lines.append("nvidia-smi · " + hw.probe("nvidia-smi",
                         "--query-gpu=pci.bus_id,name,driver_version", "--format=csv,noheader"))
    return "\n".join(lines)


def _native_plan(host, ref, packages, gpu):
    manager = provider(ref.source)
    plan = manager.plan_install(ref.id)
    if plan.blocked:
        raise Unavailable(plan.blocked)
    changes = plan.changes
    if ref.source == "Pacman":
        rows = hw.probe("pacman", "-Sp", "--print-format", "%r\t%n\t%v", ref.id)
        resolved = []
        for line in rows.splitlines():
            fields = line.split("\t")
            if len(fields) != 3 or not _trusted(replace(ref, origin=fields[0]), host):
                raise Unavailable("Проверь план зависимостей Pacman.")
            if fields[1] in packages:
                raise Unavailable(f"Проверь существующую зависимость · {fields[1]}")
            resolved.append(Change("install", fields[1], new=fields[2], requested=fields[1] == ref.id))
        changes = tuple(resolved)
    if not any(c.requested and c.package == ref.id and c.new == ref.candidate for c in changes):
        raise Unavailable("Изменилась версия или цель установки.")
    for change in changes:
        if change.action != "install":
            raise Unavailable(f"Проверь конфликт · {change.action} {change.package}")
        if gpu.vendor == "10de":
            conflict = _nvidia_conflict(gpu, _version(ref.candidate), change.package, change.new)
            if conflict:
                raise Unavailable(f"{_NO_PACKAGE} · {conflict}. {_MANUAL}")
        if ref.source == "APT" and not change.requested:
            dep = manager.info(change.package)
            if not _trusted(dep, host) or dep.candidate != change.new:
                raise Unavailable(f"Проверь происхождение зависимости · {change.package}")
    return replace(plan, action="drivers install", changes=changes)


def plan_install(pci="") -> list[OperationPlan]:
    host, gpus = hw.host(), hw.scan()
    nvidia = [g for g in gpus if g.vendor == "10de"]
    if pci:
        gpus = [g for g in gpus if pci in (g.slot, g.pci)]
    if not gpus:
        raise Unavailable(f"GPU не определён · {_NO_PACKAGE}. Проверь lspci -Dnnk.")
    if len(gpus) != 1:
        raise Unavailable("Несколько GPU. Укажи --pci и адрес · " + ", ".join(g.slot for g in gpus))
    gpu = gpus[0]
    packages = _installed(host)
    row, ref, reasons = _review(host, gpu, packages)
    details = (f"{gpu.pci} · {gpu.name} · {gpu.module}",
               f"{row['candidate']} · {row['origin']}",
               f"Kernel {host.system.kernel} · Secure Boot {host.boot} · {host.session}")
    if gpu.vendor == "10de":
        details += (_MANUAL,)
        if len(nvidia) > 1:
            return [OperationPlan("drivers install", host.system.native, (), warnings=details,
                                  blocked="Проверь общую ветку драйвера для всех GPU NVIDIA вручную.")]
    noop = OperationPlan("drivers install", host.system.native, ())
    if reasons:
        return [replace(noop, blocked=row["status"], warnings=details + _RECOVERY)]
    if ref.id in packages:
        return [replace(noop, warnings=details + (row["status"],))]
    plan = _native_plan(host, ref, packages, gpu)
    return [replace(plan, warnings=details + plan.warnings + _RECOVERY)]


def verify(plans=None):
    """Verify package state and DKMS. A live graphics session needs a separate status check."""
    host = hw.host()
    packages = _installed(host)
    for plan in plans or []:
        for item in plan.changes:
            if not item.new or packages.get(item.package) != item.new:
                raise Unavailable(f"Установка не подтверждена · {item.package}")
            if item.requested and item.package.startswith("nvidia") and not _built(host, _version(item.new)):
                raise Unavailable("Проверь DKMS для всех ядер до перезагрузки.")
    if plans is None:
        for gpu in hw.scan():
            ref = _candidate(host, gpu)
            if ref.id not in packages:
                raise Unavailable(f"Установка не подтверждена · {ref.id}")
            if gpu.vendor == "10de" and not _built(host, _version(packages[ref.id])):
                raise Unavailable("Состояние DKMS не подтверждено.")
