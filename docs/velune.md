# Integrating the Debian 13 packages into a Velune test ISO

Build both packages from one checkout with `dpkg-buildpackage -us -uc -b`. Verify checksums and inspect `dpkg-deb --info` for each output before adding it to a disposable image build. Use only a Trixie package pool and matching architecture. The packages contain architecture-independent Python code.

For a separate Debian live-build tree, copy the two verified files from the build output directory into the local package directory.

```bash
install -d /path/to/velune-build/config/packages.chroot
install -m644 nebryx_3.0.0_all.deb nebryx-gui_3.0.0_all.deb /path/to/velune-build/config/packages.chroot/
```

Include the runtime dependencies from `debian/control` in the image package lists. Include sudo, a terminal emulator, SVG support and Qt Wayland for Wayland sessions. Keep repository signature checks enabled. Use the existing ISO build process in isolation. Boot the resulting image in a VM and check the following as its regular user.

```bash
cat /etc/os-release
/usr/bin/nebryx list
/usr/bin/nebryx install bash --apt --dry-run
/usr/bin/nebryx doctor
/usr/bin/nebryx gui
```

Confirm that the image exposes Debian or a recognized Velune ID, uses Debian 13 APT indexes and opens the desktop without elevated privileges. Test offline startup and keyboard navigation. To back out, remove the two local DEBs from the image recipe and rebuild a clean test ISO. This procedure does not change a running installation.
