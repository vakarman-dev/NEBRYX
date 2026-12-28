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
commands=(nebryx установить удалить найти обновить очистить список диагностика помощь версия драйверы история резервная-копия)
files=(nebryx assets/theme.json nebryx_cli/*.py)
if [[ -f nebryx_gui/app.py ]]; then
    files+=(nebryx_gui/*.py design/nebryx3/assets/{theme-tokens.json,brand/*,icons/{light,dark}/*})
fi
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
    for file in "${files[@]}"; do
        rm -f -- "$lib/$file"
    done
    rm -f -- "$marker"
    for dir in nebryx_cli assets nebryx_gui design/nebryx3/assets/icons/{light,dark} \
               design/nebryx3/assets/{icons,brand} design/nebryx3/assets design/nebryx3 design; do
        [[ ! -d "$lib/$dir" ]] || rmdir --ignore-fail-on-non-empty -- "$lib/$dir"
    done
    rmdir --ignore-fail-on-non-empty -- "$lib"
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
for file in "${files[@]}"; do
    install -Dm644 -- "$file" "$lib/$file"
done
chmod 755 "$lib/nebryx"
for cmd in "${commands[@]}"; do
    [[ -L "$bin/$cmd" ]] || ln -s -- "$target" "$bin/$cmd"
done
printf 'NEBRYX установлен в %s\n' "$bin"
