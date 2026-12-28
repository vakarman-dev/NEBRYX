"""Recognize a supported system only in the presence of its native tools."""
from dataclasses import dataclass
import platform
import shutil

from .sources import Unavailable


@dataclass(frozen=True)
class Platform:
    id: str
    pretty: str
    arch: str
    kernel: str
    native: str
    flatpak: bool

    @property
    def sources(self) -> tuple[str, ...]:
        available = ("Pacman", "AUR") if self.native == "Pacman" else (self.native,) if self.native else ()
        return available + (("Flathub",) if self.flatpak else ())

    def require(self, source: str) -> None:
        if source not in self.sources:
            if source == "Flathub":
                raise Unavailable("Нет утилиты flatpak")
            if not self.native:
                raise Unavailable(f"{self.pretty} · системный менеджер не поддерживается или недоступен.")
            raise Unavailable(f"{source} недоступен для {self.pretty}. Используй {self.native}.")


def detect() -> Platform:
    try:
        release = platform.freedesktop_os_release()
    except OSError:
        release = {}
    distro = release.get("ID", "").lower()
    native = ""
    if distro in {"arch", "cachyos", "endeavouros"} and shutil.which("pacman"):
        native = "Pacman"
    elif distro in {"debian", "velune", "veluneos", "velune-os"} and all(
            shutil.which(tool) for tool in ("dpkg-query", "dpkg", "apt-cache", "apt-get")):
        native = "APT"
    return Platform(distro, release.get("PRETTY_NAME") or distro or "Linux",
                    platform.machine(), platform.release(), native, bool(shutil.which("flatpak")))
