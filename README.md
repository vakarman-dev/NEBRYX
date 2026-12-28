# NEBRYX 3.0.0

**English** · [Русский](README.ru.md) · [MIT license](LICENSE)

NEBRYX lets you search packages, review updates, inspect graphics hardware and export a local inventory from a terminal or a Qt desktop. Native package managers resolve dependencies and handle authorization. Version 3.0.0 is available as separate CLI and GUI releases. AUR publication is not included.

## Download and install 3.0.0

- [NEBRYX CLI 3.0.0](https://github.com/vakarman-dev/NEBRYX/releases/tag/v3.0.0-cli)
- [NEBRYX GUI 3.0.0](https://github.com/vakarman-dev/NEBRYX/releases/tag/v3.0.0-gui) (requires the matching CLI)

The assets come from [the successful Debian 13 and Arch CI run](https://github.com/vakarman-dev/NEBRYX/actions/runs/52386728998): 160 tests per distribution, package installation and all eight desktop screens verified in containers. Actual GPU, booted CachyOS and Velune OS testing remains outstanding.

Download the correct package and its release's `SHA256SUMS` to a separate `cli/` or `gui/` folder. Verify each downloaded package before installing: run `sha256sum --ignore-missing -c SHA256SUMS` inside the corresponding folder, and confirm the filename you downloaded is reported OK. Then, from the parent directory:

**Debian 13 (APT):**
```bash
# CLI only
sudo apt install ./cli/nebryx_3.0.0_all.deb
# CLI + GUI
sudo apt install ./cli/nebryx_3.0.0_all.deb ./gui/nebryx-gui_3.0.0_all.deb
```

**Arch Linux / CachyOS (Pacman):**
```bash
# CLI only
sudo pacman -U ./cli/nebryx-3.0.0-1-any.pkg.tar.zst
# CLI + GUI
sudo pacman -U ./cli/nebryx-3.0.0-1-any.pkg.tar.zst ./gui/nebryx-gui-3.0.0-1-any.pkg.tar.zst
```

After installation: `nebryx --version`; to open the desktop interface: `nebryx gui` as a regular user.

## Start from a checkout

Use a regular account with Bash and Python 3.11 or newer. Help and the local list run offline without Qt. The launcher uses `/usr/bin/python3`.

```bash
./nebryx --help
./nebryx list
./nebryx doctor
./install.sh
~/.local/bin/nebryx --version
```

The installer creates links in `~/.local/bin` and stores code in `~/.local/lib/nebryx`. If needed, add the directory for this shell with `export PATH="$HOME/.local/bin:$PATH"`. Run `./install.sh` again to upgrade a 2.0 user install. It retains settings, leaves shell profiles alone and refuses conflicting commands. Use `./install.sh --uninstall` to remove that copy. For a custom location, pass the same `--prefix /absolute/path` both times.

## System packages

Build from a complete checkout as a non-root user. Once build dependencies are present, neither recipe needs to fetch sources. Verify supplied artifacts with `sha256sum -c SHA256SUMS` in the matching artifact directory. Test installation in a disposable system first. For CLI only, omit the GUI file from the install command.

**Debian 13 and Velune OS** use APT and dpkg. Install build dependencies from your configured Debian 13 repositories. The resulting packages are written one directory above the checkout.

```bash
sudo apt-get install build-essential debhelper fakeroot python3
dpkg-buildpackage -us -uc -b
sudo apt-get install ../nebryx_3.0.0_all.deb ../nebryx-gui_3.0.0_all.deb
```

For a Velune image, see [the ISO integration guide](docs/velune.md). These local packages preserve the Russian command links in `/usr/bin`. Debian Lintian flags them with `file-name-in-PATH-is-not-ASCII`. CI excludes this one tag. Run `lintian ../nebryx_3.0.0_*.changes` to see the full report.

**Arch Linux and CachyOS** require `base-devel`, `python` and `sudo`. The local PKGBUILD runs its tests and produces two packages. If compression settings differ, check `makepkg --packagelist`.

```bash
LC_ALL=C.UTF-8 makepkg
sudo pacman -U ./nebryx-3.0.0-1-any.pkg.tar.zst ./nebryx-gui-3.0.0-1-any.pkg.tar.zst
```

### Open the desktop

Run **`/usr/bin/nebryx gui`** after installing both system packages, or use the NEBRYX application menu entry. For a user install use `~/.local/bin/nebryx gui`. Check `type -a nebryx` if an earlier copy takes precedence. The GUI package requires the same CLI version. For a checkout or user install, install PySide6 via the distribution. Debian needs `python3-pyside6.qtwidgets python3-pyside6.qtsvg qt6-svg-plugins` and `qt6-wayland` for Wayland. Arch uses `pyside6 qt6-svg`. Choose English or Russian and the system, light or dark theme under Settings. Some diagnostics and native tool output retain their original language.

The desktop opens a terminal for package changes so you can review prompts and authenticate directly. Install a supported terminal such as xterm or Konsole if needed. Never start the application with sudo.

## Commands

| Purpose | Examples |
| --- | --- |
| Search and list | `nebryx search firefox`, `nebryx list` |
| Preview one package | `nebryx install firefox-esr --apt --dry-run`, `nebryx install firefox --pacman --dry-run` |
| AUR and Flatpak | `nebryx install yay --aur --dry-run`, `nebryx install org.mozilla.firefox --flathub --user --dry-run` |
| Removal | `nebryx remove org.mozilla.firefox --system --dry-run` |
| Local DEB | `nebryx install-deb ./package.deb --dry-run` |
| Maintenance | `nebryx update --dry-run`, `nebryx clean --dry-run`, `nebryx doctor` |
| Hardware | `nebryx drivers detect`, `nebryx drivers list`, `nebryx drivers install --dry-run`, `nebryx drivers status` |
| Journal | `nebryx history list`, `nebryx history show ID`, `nebryx history export events.json` |
| Backup | `nebryx backup export-packages`, `nebryx backup export-config`, `nebryx backup snapshots` |
| Check a restore | `nebryx backup preview nebryx-packages.json`, `nebryx backup restore nebryx-packages.json --dry-run` |

Use one package and at most one source flag. Where results overlap, choose interactively or specify an exact ID and source. An install error stops the operation. Remove `--dry-run` only after reviewing the plan and the native manager's final transaction. A preview may write a local history entry.

- **APT** uses the configured candidate, holds and native simulation. Use `nebryx refresh` explicitly when indexes are missing. Updates use a normal upgrade. A separate `nebryx full-upgrade --dry-run` simulates APT dist-upgrade and refuses removals or conflicting Debian releases. A local DEB can run maintainer scripts as root. Verify its provenance first.
- **Pacman and AUR** share the installed database. Install yay or paru yourself if needed, review the PKGBUILD and treat AUR builds as third-party code. Updates use a full system upgrade. Local previews can differ after sync. Never refresh with standalone `pacman -Sy`. Cache cleanup needs `pacman-contrib` and keeps three recent versions.
- **Flatpak** needs an enabled Flathub remote for installs. Use `--user` or `--system` to choose a scope. Unknown distributions can only use available Flatpak functionality.

### Driver safety and recovery

Check the PCI address from `drivers detect` and use `--pci ADDRESS` when several GPUs are present. AMD and Intel normally use kernel modules and Mesa. Optional `drivers status` checks include `--firmware`, `--vulkan` and `--multilib`. For supported Pascal IDs, including GTX 1060 examples, proprietary NVIDIA 580 is a candidate only. No open module is selected for Pascal. A Debian 13 mirror may lack this branch. An AUR listing requires manual review.

Unverified PCI IDs, virtual machines, uncertain provenance, Secure Boot or an unverified DKMS build can block installation. Fresh NVIDIA setups generally require manual work. Verify the vendor support list and security updates, keep Debian suites separate and check headers for **each** kernel, especially `linux-cachyos-headers` for a matching CachyOS kernel. Check Wayland/Niri compatibility and initramfs before rebooting manually. Then run `nebryx drivers status` to verify the loaded module.

Before changing graphics packages, save a working package set and a tested recovery route. A black screen may require a TTY via Ctrl+Alt+F3. Compare `nebryx history list` with native package logs and restore known-good matching packages from trusted media or a verified snapshot. Check DKMS and initramfs again. NEBRYX never reboots automatically.

### Data and troubleshooting

Package exports record versions for reference. Restore plans resolve missing packages from current sources on the same distribution and architecture. They cannot roll back the OS. Settings live under `$XDG_CONFIG_HOME/nebryx` (default `~/.config/nebryx`). The bounded journal uses `$XDG_STATE_HOME/nebryx` (default `~/.local/state/nebryx`). Use a `.txt` path for text exports. Review logs before sharing.

If a repository is offline, check the exact source and retry later. For locks, wait for the other manager and run `nebryx doctor`. Never delete lock files. Set `NO_COLOR=1` for plain output. Exit codes include 0 for success, 1 for failed or incomplete results, 2 for invalid usage and 130 for cancellation.

## Testing

Run `python3 -B -m unittest discover` as a regular user. The tests use fake managers and temporary directories. GUI tests run offscreen when PySide6 is present. CI builds on Debian 13 and Arch, adds read-only native checks and tests the Debian desktop under Xvfb. CachyOS still needs a separate booted-system check with its real repositories, kernels, headers and graphics session.
