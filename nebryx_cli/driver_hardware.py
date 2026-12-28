"""Read-only PCI, kernel and boot probes. Never infer support from a model name."""
from dataclasses import dataclass
import os
from pathlib import Path
import re
import shutil
import subprocess

from . import platform


SYS = Path("/sys")
MODULES = Path("/lib/modules")
BOOT = Path("/boot")
UNKNOWN = "unknown"
_SLOT = r"[\da-f]{4}:[\da-f]{2}:[\da-f]{2}\.[0-7]"
# Deliberately limited to known device IDs. Do not extrapolate to an entire range.
_PASCAL = set("1b00 1b02 1b06 1b80 1b81 1b82 1ba0 1ba1 1c02 1c03 1c04 1c06 "
              "1c07 1c20 1c23 1c60 1c61 1c62 1c81 1c82 1c83 1c8c 1c8d 1cb3 "
              "1d01 1d10".split())
_AMPERE = set("2204 2206 2208 220a 2216 2230 2482 2484 2486 2488 249c 249d "
              "24a0 24dc 2503 2504 2507 2520 2560 2582 25a0".split())
_VIRTUAL = {"1af4", "1234", "15ad", "80ee", "1b36", "1414"}
_NAMES = {"1002": "AMD", "8086": "Intel", "10de": "NVIDIA"}


def _text(path):
    try:
        return path.read_text(errors="replace").strip()
    except OSError:
        return ""


def probe(*argv):
    """Missing command, insufficient access and timeout all mean unknown."""
    if not shutil.which(argv[0]):
        return UNKNOWN
    try:
        result = subprocess.run(argv, capture_output=True, stdin=subprocess.DEVNULL,
                                timeout=6, text=True, errors="replace",
                                env=dict(os.environ, LC_ALL="C"))
    except (OSError, subprocess.TimeoutExpired):
        return UNKNOWN
    out = result.stdout.strip()
    if argv == ("systemd-detect-virt",) and result.returncode == 1 and out == "none":
        return out
    return out if not result.returncode else UNKNOWN


@dataclass(frozen=True)
class GPU:
    slot: str
    vendor: str
    device: str
    module: str = UNKNOWN
    label: str = ""

    @property
    def generation(self):
        if self.vendor == "10de":
            if self.device in _PASCAL:
                return "Pascal"
            if self.device in _AMPERE:
                return "Ampere"
        if self.vendor in _VIRTUAL:
            return "VM"
        return UNKNOWN

    @property
    def name(self):
        title = self.label or _NAMES.get(self.vendor, "GPU")
        return f"{title} · {self.generation}" if self.generation != UNKNOWN else title

    @property
    def pci(self):
        return f"{self.slot} [{self.vendor}:{self.device}]"


def _lspci():
    devices = {}
    output = probe("lspci", "-Dnnk")
    for block in re.split(r"\n(?=\S)", output):
        first = block.split("\n", 1)[0]
        match = re.match(rf"({_SLOT}) .*?\[03[\da-f]{{2}}\]: (.*?) "
                         r"\[([\da-f]{4}):([\da-f]{4})\]", first, re.I)
        if not match:
            continue
        slot, label, vendor, device = match.groups()
        module = re.search(r"Kernel driver in use:\s*([\w-]+)", block)
        devices[slot.lower()] = GPU(slot.lower(), vendor.lower(), device.lower(),
                                    module[1] if module else UNKNOWN, label)
    return devices


def scan() -> list[GPU]:
    """Prefer kernel IDs and bound modules. pciutils is optional."""
    found = _lspci()
    for path in (SYS / "bus/pci/devices").glob("*"):
        if not re.fullmatch(_SLOT, path.name) or not _text(path / "class").startswith("0x03"):
            continue
        vendor, device = (_text(path / key).lower().removeprefix("0x") for key in ("vendor", "device"))
        if not all(re.fullmatch("[0-9a-f]{4}", value) for value in (vendor, device)):
            continue
        info = found.get(path.name)
        if info and (info.vendor, info.device) != (vendor, device):
            info = None
        module = info.module if info else UNKNOWN
        for link in (path / "driver/module", path / "driver"):
            try:
                module = link.readlink().name
                break
            except OSError:
                continue
        found[path.name] = GPU(path.name, vendor, device, module, info.label if info else "")
    return [found[key] for key in sorted(found)]


def secure_boot():
    directory = SYS / "firmware/efi/efivars"
    try:
        data = (directory / "SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c").read_bytes()
        if len(data) == 5 and data[4] in (0, 1):
            return "enabled" if data[4] else "disabled"
    except OSError:
        pass
    state = probe("mokutil", "--sb-state")
    if state.startswith("SecureBoot enabled"):
        return "enabled"
    if state.startswith("SecureBoot disabled"):
        return "disabled"
    return UNKNOWN


def _headers(release):
    kernel = MODULES / release
    base = _text(kernel / "pkgbase")
    package = f"{base}-headers" if base else f"linux-headers-{release}"
    build = kernel / "build"
    exact = _text(build / "include/config/kernel.release") == release
    # Debian's split header packages may provide UTS_RELEASE instead.
    if not exact:
        exact = f'#define UTS_RELEASE "{release}"' in _text(build / "include/generated/utsrelease.h")
    return "OK" if exact and (build / "Makefile").is_file() else f"{UNKNOWN} ({package})"


def _image(release):
    # UKIs and nonstandard layouts need manual verification.
    names = [f"initrd.img-{release}", f"initramfs-{release}.img"]
    base = _text(MODULES / release / "pkgbase")
    if re.fullmatch(r"[a-z0-9.+_-]+", base):
        names.append(f"initramfs-{base}.img")
    for name in names:
        path = BOOT / name
        try:
            if path.is_file() and path.stat().st_size:
                return str(path)
        except OSError:
            continue
    return UNKNOWN


@dataclass(frozen=True)
class Host:
    system: platform.Platform
    virt: str
    boot: str
    headers: dict[str, str]
    dkms: str
    initramfs: str
    session: str
    modeset: str
    fbdev: str
    free: int
    images: dict[str, str]

    def summary(self):
        return {
            "OS": self.system.pretty, "Kernel": f"{self.system.kernel} · {self.system.arch}",
            "VM / container": self.virt, "Secure Boot": self.boot,
            "Headers": ", ".join(f"{k} {v}" for k, v in self.headers.items()),
            "DKMS": self.dkms or "нет записей",
            "initramfs tool": self.initramfs,
            "initramfs": ", ".join(f"{k} {v}" for k, v in self.images.items()),
            "Session": self.session,
            "nvidia_drm modeset / fbdev": f"{self.modeset} / {self.fbdev}",
            "Свободно /": f"{self.free / 2**30:.1f} GiB",
        }


def host() -> Host:
    system = platform.detect()
    kernels = {system.kernel}
    for path in MODULES.glob("*"):
        if re.fullmatch(r"[0-9][\w.+-]*", path.name) and (path / "kernel").is_dir():
            kernels.add(path.name)
    tool = next((name for name in ("update-initramfs", "mkinitcpio", "dracut", "booster")
                 if shutil.which(name)), UNKNOWN)
    display = os.getenv("XDG_SESSION_TYPE") or ("wayland" if os.getenv("WAYLAND_DISPLAY") else UNKNOWN)
    session = f"{display} · {os.getenv('XDG_CURRENT_DESKTOP') or UNKNOWN}"
    root = SYS / "module/nvidia_drm/parameters"
    return Host(system, probe("systemd-detect-virt"), secure_boot(),
                {k: _headers(k) for k in sorted(kernels)}, probe("dkms", "status"),
                tool, session, _text(root / "modeset") or UNKNOWN,
                _text(root / "fbdev") or UNKNOWN, shutil.disk_usage("/").free,
                {k: _image(k) for k in sorted(kernels)})
