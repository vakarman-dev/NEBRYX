import unittest
from unittest.mock import patch

from nebryx_cli import platform
from nebryx_cli.sources import Unavailable


class PlatformTests(unittest.TestCase):
    def probe(self, distro, missing=()):
        with patch("platform.freedesktop_os_release", return_value={"ID": distro, "ID_LIKE": "arch debian"}), \
                patch("shutil.which", side_effect=lambda exe: None if exe in missing else "/bin/" + exe):
            return platform.detect()

    def test_native(self):
        for distro in ("arch", "cachyos", "endeavouros"):
            self.assertEqual(self.probe(distro).sources, ("Pacman", "AUR", "Flathub"))
        for distro in ("debian", "velune", "veluneos"):
            self.assertEqual(self.probe(distro).sources, ("APT", "Flathub"))

    def test_unsupported(self):
        for distro, missing in (("other", ()), ("arch", ("pacman",)), ("debian", ("dpkg-query",))):
            host = self.probe(distro, missing)
            self.assertEqual(host.sources, ("Flathub",))
            with self.assertRaises(Unavailable):
                host.require("APT")

    def test_no_cross_platform_fallback(self):
        with self.assertRaises(Unavailable):
            self.probe("debian").require("Pacman")
        self.assertEqual(self.probe("arch", ("flatpak",)).sources, ("Pacman", "AUR"))
