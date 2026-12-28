# Local split build from a complete, trusted NEBRYX source checkout.
pkgbase=nebryx
pkgname=(nebryx nebryx-gui)
pkgver=3.0.0
pkgrel=1
pkgdesc='Linux package management, hardware checks and system diagnostics'
arch=(any)
url='https://github.com/vakarman-dev/NEBRYX'
license=(MIT)
makedepends=('python>=3.11')
options=('!debug')

check() {
    cd "$startdir"
    QT_QPA_PLATFORM=offscreen python3 -B -m unittest discover
}

package_nebryx() {
    depends=('python>=3.11' pacman sudo)
    optdepends=('yay: interactive AUR builds' 'paru: alternative AUR helper'
                'pacman-contrib: paccache cache previews and cleanup'
                'flatpak: manage apps by scope' 'pciutils: PCI device names'
                'dkms: module checks' 'mokutil: Secure Boot checks'
                'nebryx-gui: Qt interface')
    cd "$startdir"
    local lib="$pkgdir/usr/lib/nebryx" cmd
    install -Dm755 nebryx "$lib/nebryx"
    install -Dm644 nebryx_cli/*.py -t "$lib/nebryx_cli"
    install -Dm644 assets/theme.json -t "$lib/assets"
    install -Dm644 packaging/nebryx.1 -t "$pkgdir/usr/share/man/man1"
    install -Dm644 LICENSE -t "$pkgdir/usr/share/licenses/$pkgname"
    install -d "$pkgdir/usr/bin"
    for cmd in nebryx установить удалить найти обновить очистить список диагностика помощь версия драйверы история резервная-копия; do
        ln -s ../lib/nebryx/nebryx "$pkgdir/usr/bin/$cmd"
        if [[ $cmd != nebryx ]]; then
            ln -s nebryx.1 "$pkgdir/usr/share/man/man1/$cmd.1"
        fi
    done
}

package_nebryx-gui() {
    pkgdesc='NEBRYX graphical system center'
    depends=("nebryx=$pkgver-$pkgrel" pyside6 qt6-svg)
    optdepends=('noto-fonts: UI typeface' 'xterm: interactive package prompts'
                'konsole: alternative terminal for package prompts')
    cd "$startdir"
    local lib="$pkgdir/usr/lib/nebryx" file
    install -Dm644 nebryx_gui/*.py -t "$lib/nebryx_gui"
    for file in design/nebryx3/assets/{theme-tokens.json,brand/*,icons/{light,dark}/*}; do
        install -Dm644 "$file" "$lib/$file"
    done
    install -Dm755 packaging/nebryx-gui -t "$pkgdir/usr/bin"
    install -d "$pkgdir/usr/share/man/man1"
    ln -s nebryx.1.gz "$pkgdir/usr/share/man/man1/nebryx-gui.1.gz"
    install -Dm644 packaging/nebryx.desktop -t "$pkgdir/usr/share/applications"
    install -Dm644 design/nebryx3/assets/brand/nebryx.svg -t "$pkgdir/usr/share/icons/hicolor/scalable/apps"
    install -Dm644 design/nebryx3/assets/brand/nebryx.png -t "$pkgdir/usr/share/icons/hicolor/512x512/apps"
    install -Dm644 LICENSE -t "$pkgdir/usr/share/licenses/$pkgname"
}
