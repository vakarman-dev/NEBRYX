"""Driver resolver safety checks across installed and planned package sets."""
import unittest
from unittest.mock import patch

from nebryx_cli import drivers
from nebryx_cli.models import PackageRef, OperationPlan, Change
from nebryx_cli.sources import Unavailable
from tests.test_drivers import HOST, MIRROR, PASCAL


class NvidiaDependencies(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(drivers.hw, "host", return_value=HOST))
        self.enterContext(patch.object(drivers.hw, "scan", return_value=[PASCAL]))
        self.enterContext(patch.object(drivers.hw, "probe", return_value="NVIDIA"))
        self.installed = self.enterContext(patch.object(drivers, "_installed", return_value={}))
        self.manager = self.enterContext(patch.object(drivers, "provider")).return_value

    def resolve(self, dependency, version):
        def info(name):
            candidate = version if name == dependency else "580.99-1"
            return PackageRef(name, name, "APT", candidate=candidate, origin=MIRROR)

        self.manager.info.side_effect = info
        self.manager.plan_install.return_value = OperationPlan(
            "install", "APT", ("sudo", "apt-get", "install", "nvidia-driver"),
            (Change("install", "nvidia-driver", new="580.99-1", requested=True),
             Change("install", dependency, new=version)))
        return drivers.plan_install()[0]

    def test_pascal_blocks_open_module_in_resolved_dependencies(self):
        for name in ("nvidia-open-kernel-dkms", "nvidia-580xx-open-dkms", "nvidia-kernel-open:amd64"):
            with self.subTest(name=name), self.assertRaisesRegex(Unavailable, "открытым"):
                self.resolve(name, "580.99-1")

    def test_conflicting_driver_components(self):
        for name in ("nvidia-kernel-dkms", "nvidia-smi", "libnvidia-glcore:i386",
                     "nvidia-570xx-utils", "lib32-nvidia-utils"):
            with self.subTest(name=name), self.assertRaisesRegex(Unavailable, "Конфликт версий"):
                self.resolve(name, "570.71-2")
        self.installed.return_value = {"nvidia-570xx-dkms": "570.71-2"}
        self.assertIn("Конфликт версий", self.resolve("nvidia-kernel-dkms", "580.99-1").blocked)

    def test_compatible_version_and_independently_versioned_helpers(self):
        for name, version in (("nvidia-kernel-dkms", "1:580.99-2"),
                              ("nvidia-support", "2024.1-1"), ("nvidia-kernel-common", "2024.3")):
            with self.subTest(name=name):
                self.assertTrue(self.resolve(name, version).argv)
