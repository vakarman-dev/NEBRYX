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
