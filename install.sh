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
prefix=$(realpath -ms -- "$prefix")
[[ "$prefix" != / && "$prefix" == "$(realpath -m -- "$prefix")" ]] || {
    echo 'Проверь каталог установки и символические ссылки.' >&2
    exit 2
}
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
bin="$prefix/bin"
lib="$prefix/lib/nebryx"
target=../lib/nebryx/nebryx
legacy_commands=(nebryx установить удалить найти обновить очистить список диагностика помощь)
commands=("${legacy_commands[@]}" версия драйверы история резервная-копия)
legacy=(nebryx assets/theme.json nebryx_cli/{__init__,cli,operations,progress,runner,sources,ui}.py)
files=("${legacy[@]}" nebryx_cli/{api,apt,arch,backup,config,driver_hardware,drivers,execution,flatpak,history,models,platform,providers,services,storage,system,terminal}.py)
gui=(nebryx_gui/{__init__,app,jobs,pages,theme,widgets}.py
     design/nebryx3/assets/{theme-tokens.json,brand/nebryx.{png,svg}})
for icon in alert backup check chevron clean close diagnostics drivers error filter gpu history info \
            install lock network overview packages remove search settings shield storage terminal updates; do
    gui+=(design/nebryx3/assets/icons/{light,dark}/"$icon".{png,svg})
done
marker="$lib/.nebryx-cli"
dirs=(nebryx_cli assets nebryx_gui design/nebryx3/assets/icons/{light,dark}
      design/nebryx3/assets/{icons,brand} design/nebryx3/assets design/nebryx3 design)

refuse() {
    echo "Чужой файл, каталог или ссылка: $1" >&2
    exit 1
}

# Preflight the entire destination before changing links or removing any files.
destinations=("$bin" "$prefix/lib" "$lib")
for dir in "${dirs[@]}"; do destinations+=("$lib/$dir"); done
for dir in "${destinations[@]}"; do
    [[ ! -L "$dir" && ( ! -e "$dir" || -d "$dir" ) ]] || refuse "$dir"
done
[[ ! -L "$marker" && ( ! -d "$lib" || -f "$marker" ) ]] || refuse "$lib"

declare -A known=() owned=() owned_dirs=()
for file in "${files[@]}" "${gui[@]}"; do known[$file]=1; done
if [[ -f "$marker" ]]; then
    # 2.0 left an empty marker. It never installed the GUI or the new modules.
    if [[ -s "$marker" ]]; then
        mapfile -t installed < "$marker"
        installed_commands=("${commands[@]}")
    else
        installed=("${legacy[@]}")
        installed_commands=("${legacy_commands[@]}")
    fi
    for file in "${installed[@]}"; do
        [[ "$file" =~ ^[a-z0-9_./-]+$ && ${known[$file]:-} ]] || refuse "$marker"
        [[ ! -L "$lib/$file" && ( ! -e "$lib/$file" || -f "$lib/$file" ) ]] || refuse "$lib/$file"
        owned[$file]=1
        dir=$file
        while [[ $dir == */* ]]; do
            dir=${dir%/*}
            owned_dirs[$dir]=1
        done
    done
fi

if [[ $mode == uninstall ]]; then
    [[ -f "$marker" ]] || { echo 'NEBRYX не установлен в этом каталоге.'; exit 0; }
    for cmd in "${installed_commands[@]}"; do
        if [[ -L "$bin/$cmd" && $(readlink -- "$bin/$cmd") == "$target" ]]; then
            rm -- "$bin/$cmd"
        fi
    done
    for file in "${installed[@]}"; do
        rm -f -- "$lib/$file"
    done
    rm -f -- "$marker"
    for dir in "${dirs[@]}"; do
        [[ ! ${owned_dirs[$dir]:-} || ! -d "$lib/$dir" ]] || rmdir --ignore-fail-on-non-empty -- "$lib/$dir"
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
if [[ -f nebryx_gui/app.py ]]; then
    files+=("${gui[@]}")
fi
for file in "${files[@]}"; do
    [[ -f "$file" && ! -L "$file" ]] || refuse "$file"
    [[ ${owned[$file]:-} || ( ! -e "$lib/$file" && ! -L "$lib/$file" ) ]] || refuse "$lib/$file"
done
install -d -- "$bin" "$lib"
for file in "${files[@]}"; do
    install -Dm644 -- "$file" "$lib/$file"
done
chmod 755 "$lib/nebryx"
manifest=$(mktemp "$lib/.manifest.XXXXXX")
printf '%s\n' "${files[@]}" > "$manifest"
mv -T -- "$manifest" "$marker"
for cmd in "${commands[@]}"; do
    [[ -L "$bin/$cmd" ]] || ln -s -- "$target" "$bin/$cmd"
done
printf 'NEBRYX установлен в %s\n' "$bin"
