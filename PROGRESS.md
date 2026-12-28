# NEBRYX 3.0.0

## A · Audit

Started from a clean checkout of `59dc2a3` on a separate branch. The existing
CLI uses Python 3.11+, Bash aliases, a PTY bridge, a progress recognizer,
Pacman, AUR RPC and Flatpak probes. Keep those, the 2.0 terminal fixtures,
MIT license and user installer. The GUI entry point imports an absent module.
Neither PKGBUILD nor .SRCINFO is tracked at this revision. The original design
kit lives under design/nebryx3, separate from the terminal assets.

Baseline on Debian 13 as uid 1000, `python3 -B -m unittest discover` passed
62 tests before changes. Added four regression checks for offline CLI import,
single target, unsafe Flatpak ID and query timeout. Next, implement platform
detection and a common provider and transaction model.

## B · Core

Explicit distro ID plus native executables, optional Flatpak, typed immutable
package references, changes, plans and operation results. 69 tests passed
including Arch/CachyOS, Debian/Velune and unsupported host fixtures. Next,
native adapters, query error handling and simulation.

## C · Providers

96 tests passed with simulated managers and isolated XDG paths. The original
Arch fixture now supplies its distro ID and helper availability on all hosts.
The host's dpkg database and a simulated local DEB were read without root.
The clean Arch container returned 171 installed packages and correctly warned
about missing sync databases. In a Debian 13 build container an interrupted
dpkg configuration blocked a simulated install as intended. Repeat on a
clean image after preparing build dependencies. Next, unified CLI and execution.

## D · CLI and execution

A second kit supplied during development was compared byte for byte with the
first. SHA-256 `0df27fc70e9a25691aa58f70837bc7c452a5f992cf8a2691eefd68630bb8c44b`.
All files in design/nebryx3 match it. No first-kit-only work was present.

Integrated the CLI with source-aware inventory, native plans, update and clean
confirmation, XDG storage, journal and read-only host diagnostics. Added
Russian entry points, scoped Flatpak and detailed help. Kept the PTY and
existing 2.0 terminal output fixtures. Staged-tree test suite passed. A clean
Debian 13 container resolved firefox-esr via trixie-security, simulated 122
changes and blocked removal of bash. Next, driver policy and fixtures.

## E · Driver policy

Staged-tree suite passed including 11 driver fixtures. PCI and module probes
reported no GPU in the development container. An unverified install plan was
refused. No host drivers changed. First-time NVIDIA kernel module setup is
manual when exact DKMS compatibility cannot be established. Next, backup
validation, recovery plans and system integration.

## F · System services

Staged-tree suite passed. Checked typed backup exports, private files,
confirmation, migration, partial failures, retention and redaction. Read and
previewed a 1,442-package Debian inventory. Snapshots require positive
evidence and are never created or applied automatically. Next, Qt testing.

## G · Graphical interface

All 145 staged-tree tests passed with Qt. Live read-only smoke tests traversed
all eight screens, typed a package query and checked the installed bash entry
on Debian 13 under Xvfb (X11) and Weston (Wayland headless). A lost Esc event
when Xvfb lacked a window manager was reproduced and fixed. Native package
prompts stay in a terminal and the GUI consumes the CLI exit status. Next,
distribution packages and independent regression checks.

## H · Packaging

Built both split packages in each isolated container from the Git index as
user builder. Debian 13 ran all 145 tests. The Arch base-devel image ran 137
and skipped eight Qt tests. Installed both DEBs and the Arch CLI inside the
containers. Validated Debian applications on Xvfb and headless Weston, tested
the terminal handoff with an APT dry run and read a real Arch inventory.
The full Lintian report identified 12 non-ASCII names under /usr/bin, the
required Russian command aliases. CI exempts that tag alone. Next, independent
regression fixes, clean rebuild, checksum and handover.

## I · Review and migration

The Debug Agent and four workers reproduced and fixed indirect open NVIDIA
dependencies, overwrite and redaction errors, partial update previews, and
installer ownership conflicts. Checked migration using the installer from
`git archive 59dc2a3` and a temporary home. The new installer preserved
preferences across upgrade and uninstall. Added an explicit guarded Debian
full upgrade, local DEB digest comparison on revalidation, and an interactive
AUR review requirement. All 160 tests passed with Qt. Both initial GitHub
Actions builds passed. The updated workflow additionally installs the packages
inside its disposable jobs. Final verification and limitations are recorded
in docs/REPORT.md.

Final package verification for `c7416ad` passed on both GitHub Actions jobs
including installed CLI and Qt checks. See [the report](docs/REPORT.md) for
commands, local artifact hashes, limitations and installation instructions.
No release, tag, AUR submission or merge was performed.
