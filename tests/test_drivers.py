"""No sudo or real package operations. All hardware and metadata are fixtures."""
from dataclasses import replace
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch, Mock

from nebryx_cli import drivers, driver_hardware as hw
from nebryx_cli.models import PackageRef, OperationPlan, Change
from nebryx_cli.platform import Platform
from nebryx_cli.sources import Unavailable


PASCAL = hw.GPU("0000:01:00.0", "10de", "1c03", "nvidia", "GTX 1060")
AMPERE = hw.GPU("0000:02:00.0", "10de", "2484", "nvidia", "RTX 3070")
INTEL = hw.GPU("0000:00:02.0", "8086", "46a6", "i915")
AMD = hw.GPU("0000:05:00.0", "1002", "67df", "amdgpu")
DEBIAN = Platform("debian", "Debian 13", "x86_64", "6.12.0", "APT", False)
ARCH = Platform("cachyos", "CachyOS", "x86_64", "6.17.1-cachyos", "Pacman", False)
MIRROR = "500 https://deb.debian.org/debian trixie/non-free amd64 Packages"
DKMS = "nvidia-current/580.99, 6.12.0, x86_64: installed"
HOST = hw.Host(DEBIAN, "none", "disabled", {"6.12.0": "OK"}, DKMS, "update-initramfs",
               "wayland · niri", "Y", "Y", 30 * 2**30, {"6.12.0": "/boot/initrd.img-6.12.0"})


class Hardware(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(hw, "SYS", self.root))
        self.enterContext(patch.object(hw, "MODULES", self.root / "modules"))
        self.probe = self.enterContext(patch.object(hw, "probe", return_value=hw.UNKNOWN))

    def test_pci_sysfs_and_lspci_fallback(self):
        self.probe.return_value = """0000:01:00.0 VGA compatible controller [0300]: GTX 1060 [10de:1c03] (rev a1)
        Kernel driver in use: nouveau
0000:02:00.0 3D controller [0302]: RTX 3070 [10de:2484]
        Kernel driver in use: nvidia
0000:02:00.1 Audio device [0403]: NVIDIA Audio [10de:228b]
"""
        path = self.root / "bus/pci/devices" / PASCAL.slot
        path.mkdir(parents=True)
        for key, value in {"class": "0x030000", "vendor": "0x10de", "device": "0x1c03"}.items():
            (path / key).write_text(value)
        (path / "driver").symlink_to("../../../drivers/nvidia")
        self.assertEqual(hw.scan(), [PASCAL, AMPERE])
        self.probe.return_value = hw.UNKNOWN
        self.assertEqual(hw.scan(), [replace(PASCAL, label="")])

    def test_headers_secure_boot(self):
        kernel = self.root / "modules" / ARCH.kernel
        kernel.mkdir(parents=True)
        (kernel / "pkgbase").write_text("linux-cachyos\n")
        self.assertIn("linux-cachyos-headers", hw._headers(ARCH.kernel))
        with patch.object(hw, "BOOT", self.root):
            self.assertEqual(hw._image(ARCH.kernel), hw.UNKNOWN)
            (self.root / "initramfs-linux-cachyos.img").write_bytes(b"fixture")
            self.assertIn("linux-cachyos", hw._image(ARCH.kernel))
        config = kernel / "build/include/config"
        config.mkdir(parents=True)
        (kernel / "build/Makefile").touch()
        (config / "kernel.release").write_text(ARCH.kernel)
        self.assertEqual(hw._headers(ARCH.kernel), "OK")
        self.assertEqual(hw.secure_boot(), hw.UNKNOWN)
        efivar = self.root / "firmware/efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c"
        efivar.parent.mkdir(parents=True)
        efivar.write_bytes(bytes([6, 0, 0, 0, 1]))
        self.assertEqual(hw.secure_boot(), "enabled")


class Plans(unittest.TestCase):
    def setUp(self):
        self.host = self.enterContext(patch.object(hw, "host", return_value=HOST))
        self.gpus = self.enterContext(patch.object(hw, "scan", return_value=[PASCAL]))
        self.read = self.enterContext(patch.object(hw, "probe", return_value="NVIDIA"))
        self.packages = self.enterContext(patch.object(drivers, "_installed", return_value={}))
        self.manager = Mock()
        self.manager.info.side_effect = lambda name: PackageRef(name, name, "APT",
                                                               candidate="580.99-1", origin=MIRROR)
        self.manager.plan_install.side_effect = lambda name: OperationPlan(
            "install", "APT", ("sudo", "apt-get", "--no-remove", "install", "--", name),
            (Change("install", name, new="580.99-1", requested=True),), requires_root=True)
        self.provider = self.enterContext(patch.object(drivers, "provider", return_value=self.manager))
        self.enterContext(patch.object(subprocess, "Popen", side_effect=AssertionError("unexpected process")))

    def test_pascal_matching_abi_and_proprietary_only(self):
        plan, = drivers.plan_install()
        self.assertEqual(plan.argv[-1], "nvidia-driver")
        self.assertNotIn("nvidia-open", str(plan.argv))
        self.assertIn("TTY", " ".join(plan.warnings))
        self.assertIn("чёрного экрана", " ".join(plan.warnings))
        self.assertIn("Pascal", drivers.report("list"))
        self.packages.return_value = {"nvidia-open": "580.99"}
        self.assertIn("Конфликт", drivers.plan_install()[0].blocked)

    def test_pascal_trixie_older_and_foreign(self):
        for version, repo in [("550.123", MIRROR), ("580.99", MIRROR.replace("trixie", "bookworm")),
                              ("580.99", MIRROR.replace("deb.debian.org", "ubuntu.com"))]:
            with self.subTest(version=version, repo=repo):
                self.manager.info.side_effect = None
                self.manager.info.return_value = PackageRef("nvidia-driver", "", "APT",
                                                            candidate=version, origin=repo)
                plan, = drivers.plan_install()
                self.assertFalse(plan.argv)
                self.assertIn("нет проверенного совместимого пакета", plan.blocked)
        self.manager.plan_install.assert_not_called()

    def test_pascal_aur_only_manual_review(self):
        self.host.return_value = replace(HOST, system=ARCH)
        self.manager.info.side_effect = [Unavailable("no native package"),
            PackageRef("nvidia-580xx-dkms", "", "AUR", candidate="580.99-1", origin="AUR RPC")]
        plan, = drivers.plan_install()
        self.assertIn("PKGBUILD", plan.blocked)
        self.assertFalse(plan.argv)
        self.provider.assert_called_with("AUR")

    def test_ampere_and_kernel_incompatibilities(self):
        self.gpus.return_value = [AMPERE]
        self.assertIn("Ampere", drivers.devices()[0]["name"])
        for failure in ({"boot": "enabled"}, {"boot": hw.UNKNOWN}, {"free": 1}, {"dkms": ""}, {"images": {}},
                        {"virt": "kvm"}, {"modeset": "N"}, {"initramfs": hw.UNKNOWN},
                        {"headers": {"6.12.0": "OK", "6.18.1": "OK"}}, {"headers": {"6.12.0": "unknown"}}):
            with self.subTest(failure=failure):
                self.host.return_value = replace(HOST, **failure)
                self.assertTrue(drivers.plan_install()[0].blocked)
        self.host.return_value = replace(HOST, system=ARCH)
        drivers.devices()
        self.manager.info.assert_called_with("nvidia-open-dkms")

    def test_multigpu_explicit_selection_and_no_reinstallation(self):
        self.gpus.return_value = [INTEL, PASCAL, AMD]
        self.assertEqual(len(drivers.devices()), 3)
        with self.assertRaisesRegex(Unavailable, "--pci"):
            drivers.plan_install()
        for gpu in (INTEL, AMD):
            self.packages.return_value = {}
            plan, = drivers.plan_install(gpu.slot)
            self.assertEqual(plan.argv[-1], "libgl1-mesa-dri")
            self.packages.return_value = {"libgl1-mesa-dri": "24.0"}
            self.assertFalse(drivers.plan_install(gpu.pci)[0].argv)
        self.assertNotIn("i386", drivers.report())
        self.assertIn("mesa-vulkan-drivers:i386", drivers.report(vulkan=True, multilib=True))
        self.assertIn("firmware-amd-graphics", drivers.report(firmware=True))

    def test_arch_mesa_native_preview(self):
        self.host.return_value = replace(HOST, system=ARCH)
        self.gpus.return_value = [AMD]
        self.manager.info.side_effect = None
        self.manager.info.return_value = PackageRef("mesa", "", "Pacman", candidate="25.1", origin="extra")
        self.manager.plan_install.side_effect = None
        self.manager.plan_install.return_value = OperationPlan("install", "Pacman",
            ("sudo", "pacman", "-S", "--needed", "mesa"), requires_root=True)
        self.read.return_value = "extra\tmesa\t25.1"
        self.assertEqual(drivers.plan_install()[0].changes[0].new, "25.1")
        self.read.return_value = "custom\tmesa\t25.1"
        with self.assertRaises(Unavailable):
            drivers.plan_install()

    def test_two_nvidia_cards_need_a_common_driver(self):
        self.gpus.return_value = [PASCAL, AMPERE]
        self.assertIn("общую ветку", drivers.plan_install(AMPERE.slot)[0].blocked)
        self.manager.plan_install.assert_not_called()

    def test_vm_unknown_id_and_missing_gpu(self):
        for card in (hw.GPU("0000:00:02.0", "1af4", "1050"), replace(PASCAL, device="ffff")):
            self.gpus.return_value = [card]
            self.assertTrue(drivers.plan_install()[0].blocked)
        self.manager.info.assert_not_called()
        self.gpus.return_value = []
        self.assertIn("не определено", drivers.report())
        with self.assertRaises(Unavailable):
            drivers.plan_install()

    def test_verification_dkms_and_package(self):
        plans = drivers.plan_install()
        with self.assertRaises(Unavailable):
            drivers.verify(plans)
        self.packages.return_value = {"nvidia-driver": "580.99-1"}
        drivers.verify(plans)
        self.host.return_value = replace(HOST, dkms=hw.UNKNOWN)
        with self.assertRaisesRegex(Unavailable, "DKMS"):
            drivers.verify(plans)
        self.assertIn("nvidia-smi", drivers.report())
