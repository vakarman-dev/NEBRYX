#!/usr/bin/env bash
# Install only NEBRYX itself. No package manager, shell profile or service changes.
set -euo pipefail

prefix="$HOME/.local"
mode=install
while (( $# )); do
    case "$1" in
        --prefix) prefix=${2:?Укажи абсолютный путь}; shift 2 ;;
        --uninstall) mode=uninstall; shift ;;
        *) printf 'Использование: %s [--prefix КАТАЛОГ] [--uninstall]\n' "$0" >&2; exit 2 ;;
    esac
done
[[ "$prefix" == /* && "$prefix" != / ]] || { echo 'Проверь путь установки.' >&2; exit 2; }
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
bin="$prefix/bin"
lib="$prefix/lib/nebryx"
target=../lib/nebryx/nebryx
commands=(nebryx установить удалить найти обновить очистить список диагностика помощь)
modules=(__init__ cli operations progress runner sources ui)
marker="$lib/.nebryx-cli"

if [[ -L "$lib" || ( -e "$lib" && ! -f "$marker" ) ]]; then
    echo "Чужой каталог: $lib" >&2
    exit 1
fi

if [[ $mode == uninstall ]]; then
    [[ -f "$marker" ]] || { echo 'NEBRYX не установлен в этом каталоге.'; exit 0; }
    for cmd in "${commands[@]}"; do
        if [[ -L "$bin/$cmd" && $(readlink -- "$bin/$cmd") == "$target" ]]; then
            rm -- "$bin/$cmd"
        fi
    done
    for module in "${modules[@]}"; do
        rm -f -- "$lib/nebryx_cli/$module.py"
    done
    rm -f -- "$lib/nebryx" "$lib/assets/theme.json" "$marker"
    rmdir --ignore-fail-on-non-empty -- "$lib/nebryx_cli" "$lib/assets" "$lib"
    echo 'NEBRYX удалён.'
    exit 0
fi

for cmd in "${commands[@]}"; do
    if [[ -e "$bin/$cmd" || -L "$bin/$cmd" ]]; then
        if [[ ! -f "$marker" || ! -L "$bin/$cmd" || $(readlink -- "$bin/$cmd") != "$target" ]]; then
            echo "Команда уже существует: $bin/$cmd" >&2
            exit 1
        fi
    fi
done
install -d -- "$bin" "$lib/nebryx_cli" "$lib/assets"
install -m644 /dev/null "$marker"
install -m755 nebryx "$lib/"
install -m644 assets/theme.json "$lib/assets/"
for module in "${modules[@]}"; do
    install -m644 "nebryx_cli/$module.py" "$lib/nebryx_cli/"
done
for cmd in "${commands[@]}"; do
    [[ -L "$bin/$cmd" ]] || ln -s -- "$target" "$bin/$cmd"
done
printf 'NEBRYX установлен в %s\n' "$bin"
