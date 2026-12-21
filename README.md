# NEBRYX
**English** | [Русский](README.ru.md)

**One CLI. Three package sources.**

![Version](https://img.shields.io/badge/version-2.0.0-blue)
![License](https://img.shields.io/badge/license-MIT-green)
![Platform](https://img.shields.io/badge/platform-Arch%20Linux-1793D1)
![Python](https://img.shields.io/badge/Python-3.11%2B-yellow)

**English** | [Русский](README.ru.md)

## About

NEBRYX is a unified command-line package management tool for Arch Linux and Arch-based distributions.

It brings Pacman, AUR and Flatpak together through a single command-line interface, making software management simpler and more convenient.

## Features

- Unified package management.
- Pacman, AUR and Flatpak support.
- Automatic package source detection.
- Interactive package source selection.
- Package installation and removal.
- System and package updates.
- Package search.
- Cache management.
- System diagnostics.
- Interactive terminal interface.
- English and Russian command aliases.

## Supported distributions

- Arch Linux
- CachyOS
- EndeavourOS
- Other compatible Arch-based distributions

## Installation

### From GitHub

```bash
git clone https://github.com/vakarman-dev/NEBRYX.git
cd NEBRYX
bash install.sh
```

### From AUR

AUR publication is currently in progress.

## Commands

| Command | Description |
|---|---|
| `nebryx install <package>` | Install a package |
| `nebryx remove <package>` | Remove a package |
| `nebryx search <package>` | Search for packages |
| `nebryx update` | Update packages |
| `nebryx clean` | Clean package caches |
| `nebryx list` | List installed packages |
| `nebryx doctor` | Run system diagnostics |
| `nebryx --help` | Display available commands |
| `nebryx --version` | Display the current version |

## Usage examples

Install a package:

```bash
nebryx install firefox
```

Search for a package:

```bash
nebryx search neovim
```

Update the system:

```bash
nebryx update
```

Run diagnostics:

```bash
nebryx doctor
```

## Requirements

- Arch Linux or a compatible distribution
- Python 3.11 or newer
- Bash
- Pacman
- sudo

### Optional dependencies

- `yay` — AUR support
- `flatpak` — Flatpak and Flathub support
- `pacman-contrib` — additional cache management

## Testing

NEBRYX includes automated tests for its command-line interface, installation process and package management operations.

```bash
python3 -B -m unittest discover
```

## Releases

Download the latest release from the [GitHub Releases](https://github.com/vakarman-dev/NEBRYX/releases) page.

## Contributing

Bug reports, feature requests and contributions are welcome.

- [Report an issue](https://github.com/vakarman-dev/NEBRYX/issues)
- [View source code](https://github.com/vakarman-dev/NEBRYX)

## License

NEBRYX is licensed under the [MIT License](LICENSE).

Copyright © 2026 vakarman-dev.

---

**NEBRYX — Package management without boundaries.**
